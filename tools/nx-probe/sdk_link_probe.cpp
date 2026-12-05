// Link probe: a title with no game code, linked like a real one (whole runtime and GPU plugin).
// Its undefined symbols are either what generated game code provides or real gaps in the
// Switch port. Not meant to run.
#include <rex/ui/windowed_app.h>

namespace rex::ui {
WindowedApp::Creator GetWindowedAppCreator() {
  return [](WindowedAppContext&) -> std::unique_ptr<WindowedApp> { return nullptr; };
}
}  // namespace rex::ui
