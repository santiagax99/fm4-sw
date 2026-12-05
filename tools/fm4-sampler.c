/*
 * fm4-sampler: tiny CPU sampling profiler, loaded with LD_PRELOAD.
 * For hosts where perf is missing and perf_event_open is blocked.
 *
 * Build: gcc -O2 -shared -fPIC -o fm4-sampler.so fm4-sampler.c -lpthread
 * Use:   FM4_SAMPLER_OUT=/path/samples.txt LD_PRELOAD=./fm4-sampler.so ./program
 * Env:   FM4_SAMPLER_OUT    output file (unset: the library does nothing)
 *        FM4_SAMPLER_US     ITIMER_PROF interval in microseconds (default 1000)
 *        FM4_SAMPLER_DEPTH  stack frames per sample (default 12, max 32)
 * Output (text, flushed every 500 ms, survives SIGKILL):
 *   S <ns> <tid> <pc0> <pc1> ...   sample, hex pcs, pc0 = interrupted pc
 *   T <tid> <comm>                 thread names, every 2 s
 *   D <drops>                      samples lost because the ring was full
 *   C <mono_ns> <process_cpu_ns>   clock pair, lets the report find the real sample interval
 *                                  (the kernel fires ITIMER_PROF on scheduler ticks only)
 * OUT.maps is a copy of /proc/self/maps (first run, then every 10 s).
 * Analyse with tools/fm4-sampler-report.py.
 */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <execinfo.h>
#include <fcntl.h>
#include <pthread.h>
#include <signal.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/syscall.h>
#include <sys/time.h>
#include <time.h>
#include <ucontext.h>
#include <unistd.h>

#define MAXD 32
#define RING_N (1u << 20)

struct rec {
	atomic_uint ready;
	uint32_t depth, tid;
	uint64_t ns;
	uint64_t pc[MAXD];
};

static struct rec *ring;
static atomic_ulong head;	/* next slot to reserve */
static atomic_ulong tail;	/* next slot to consume (writer only) */
static atomic_ulong drops;
static int depth = 12;
static char outpath[1024];

static void handler(int sig, siginfo_t *si, void *uc_)
{
	(void)sig; (void)si;
	int saved = errno;
	ucontext_t *uc = uc_;
	uint64_t rip = (uint64_t)uc->uc_mcontext.gregs[REG_RIP];
	void *bt[MAXD + 4];
	unsigned long h = atomic_load_explicit(&head, memory_order_relaxed);

	if (h - atomic_load_explicit(&tail, memory_order_acquire) >= RING_N) {
		atomic_fetch_add_explicit(&drops, 1, memory_order_relaxed);
		errno = saved;
		return;
	}
	h = atomic_fetch_add_explicit(&head, 1, memory_order_relaxed);
	struct rec *r = &ring[h & (RING_N - 1)];
	int n = backtrace(bt, depth + 3);
	int start = 3;	/* fallback: skip handler, trampoline, one more */
	for (int i = 0; i < n; i++)
		if ((uint64_t)bt[i] == rip) { start = i + 1; break; }
	struct timespec ts;
	clock_gettime(CLOCK_MONOTONIC, &ts);
	r->ns = (uint64_t)ts.tv_sec * 1000000000ull + ts.tv_nsec;
	r->tid = (uint32_t)syscall(SYS_gettid);
	uint32_t d = 0;
	r->pc[d++] = rip;
	for (int i = start; i < n && d < (uint32_t)depth; i++)
		r->pc[d++] = (uint64_t)bt[i];
	r->depth = d;
	atomic_store_explicit(&r->ready, 1, memory_order_release);
	errno = saved;
}

static void copy_maps(void)
{
	char dst[1100], buf[65536];
	snprintf(dst, sizeof dst, "%s.maps", outpath);
	int in = open("/proc/self/maps", O_RDONLY);
	int out = open(dst, O_WRONLY | O_CREAT | O_TRUNC, 0644);
	ssize_t n;
	while (in >= 0 && out >= 0 && (n = read(in, buf, sizeof buf)) > 0)
		if (write(out, buf, n) < 0) break;
	if (in >= 0) close(in);
	if (out >= 0) close(out);
}

static void write_names(int fd)
{
	DIR *d = opendir("/proc/self/task");
	struct dirent *e;
	while (d && (e = readdir(d))) {
		if (e->d_name[0] == '.') continue;
		char p[320], comm[64] = "", line[128];
		snprintf(p, sizeof p, "/proc/self/task/%s/comm", e->d_name);
		int f = open(p, O_RDONLY);
		if (f < 0) continue;
		ssize_t n = read(f, comm, sizeof comm - 1);
		close(f);
		if (n <= 0) continue;
		comm[n] = 0;
		comm[strcspn(comm, "\n")] = 0;
		int l = snprintf(line, sizeof line, "T %s %s\n", e->d_name, comm);
		if (write(fd, line, l) < 0) break;
	}
	if (d) closedir(d);
}

static void flush_ring(int fd)
{
	static char buf[1 << 16];
	size_t len = 0;
	unsigned long t = atomic_load_explicit(&tail, memory_order_relaxed);
	for (;;) {
		struct rec *r = &ring[t & (RING_N - 1)];
		if (!atomic_load_explicit(&r->ready, memory_order_acquire))
			break;
		if (len > sizeof buf - 1024) {
			if (write(fd, buf, len) < 0) {}
			len = 0;
		}
		len += snprintf(buf + len, sizeof buf - len, "S %llu %u",
				(unsigned long long)r->ns, r->tid);
		for (uint32_t i = 0; i < r->depth; i++)
			len += snprintf(buf + len, sizeof buf - len, " %llx",
					(unsigned long long)r->pc[i]);
		buf[len++] = '\n';
		atomic_store_explicit(&r->ready, 0, memory_order_relaxed);
		t++;
		atomic_store_explicit(&tail, t, memory_order_release);
	}
	if (len && write(fd, buf, len) < 0) {}
}

static void *writer(void *arg)
{
	(void)arg;
	int fd = open(outpath, O_WRONLY | O_APPEND | O_CREAT | O_TRUNC, 0644);
	if (fd < 0) return NULL;
	for (int tick = 0;; tick++) {
		if (tick % 20 == 0) copy_maps();	/* 0, 10 s, ... */
		flush_ring(fd);
		if (tick % 4 == 0) {
			char line[64];
			int l;
			write_names(fd);
			struct timespec m, p;
			clock_gettime(CLOCK_MONOTONIC, &m);
			clock_gettime(CLOCK_PROCESS_CPUTIME_ID, &p);
			l = snprintf(line, sizeof line, "C %llu %llu\n",
				     (unsigned long long)(m.tv_sec * 1000000000ull + m.tv_nsec),
				     (unsigned long long)(p.tv_sec * 1000000000ull + p.tv_nsec));
			if (write(fd, line, l) < 0) {}
			l = snprintf(line, sizeof line, "D %lu\n",
					 atomic_load(&drops));
			if (write(fd, line, l) < 0) {}
		}
		struct timespec ts = { 0, 500 * 1000 * 1000 };
		nanosleep(&ts, NULL);
	}
	return NULL;
}

__attribute__((constructor))
static void sampler_init(void)
{
	const char *o = getenv("FM4_SAMPLER_OUT"), *s;
	if (!o || !*o || strlen(o) > sizeof outpath - 8) return;
	strcpy(outpath, o);
	long us = (s = getenv("FM4_SAMPLER_US")) ? atol(s) : 1000;
	if (us < 50) us = 1000;
	if ((s = getenv("FM4_SAMPLER_DEPTH"))) depth = atoi(s);
	if (depth < 1) depth = 12;
	if (depth > MAXD) depth = MAXD;

	ring = mmap(NULL, sizeof(struct rec) * RING_N, PROT_READ | PROT_WRITE,
		    MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE, -1, 0);
	if (ring == MAP_FAILED) return;

	void *warm[4];
	backtrace(warm, 4);	/* loads libgcc_s outside the handler */

	/* the writer thread inherits the blocked SIGPROF */
	sigset_t set, old;
	sigemptyset(&set);
	sigaddset(&set, SIGPROF);
	pthread_sigmask(SIG_BLOCK, &set, &old);
	pthread_t th;
	int rc = pthread_create(&th, NULL, writer, NULL);
	pthread_sigmask(SIG_SETMASK, &old, NULL);
	if (rc) return;
	pthread_detach(th);

	struct sigaction sa;
	memset(&sa, 0, sizeof sa);
	sa.sa_sigaction = handler;
	sa.sa_flags = SA_SIGINFO | SA_RESTART;
	sigemptyset(&sa.sa_mask);
	sigaction(SIGPROF, &sa, NULL);

	struct itimerval it = { { us / 1000000, us % 1000000 },
				{ us / 1000000, us % 1000000 } };
	setitimer(ITIMER_PROF, &it, NULL);
}
