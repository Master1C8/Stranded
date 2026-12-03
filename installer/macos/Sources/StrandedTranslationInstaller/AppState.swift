import AppKit
import Foundation

enum InstallerPhase {
    case preparing, installing, ready, failed
}

struct InstallerCopy {
    let windowTitle = "VN Revival Languages for Stranded"
    let launchButton = "Launch game"
    let chooseGameButton = "Choose game…"
    let retryButton = "Retry"
    let waitHint = "This may take a few minutes"
}

@MainActor
final class AppState: ObservableObject {
    @Published private(set) var phase: InstallerPhase = .preparing
    @Published private(set) var message = "Preparing installation…"

    let copy = InstallerCopy()
    private var installation: GameInstallation?
    private var hasStarted = false

    var phaseTitle: String {
        switch phase {
        case .preparing: copy.windowTitle
        case .installing: "Installing translations"
        case .ready: "Ready"
        case .failed: "Installation failed"
        }
    }

    func start() async {
        guard !hasStarted else { return }
        hasStarted = true
        phase = .preparing
        message = "Finding Stranded…"

        if installation == nil {
            installation = GameInstallation.detect(near: Bundle.main.bundleURL)
        }
        guard let installation else {
            return fail("Stranded was not found. Choose Stranded.app.")
        }
        guard !NSWorkspace.shared.runningApplications.contains(where: {
            $0.bundleURL?.resolvingSymlinksInPath() == installation.app
        }) else {
            return fail("Close Stranded before installing, then retry.")
        }
        guard let resources = Bundle.main.resourceURL else {
            return fail("The installer resources are missing.")
        }

        phase = .installing
        message = "Installing all 24 VN Revival languages…"
        let config = resources.appendingPathComponent("PackageConfig.json")
        let payload = resources.appendingPathComponent("ModPayload")
        let root = installation.root
        do {
            let install: Task<Void, Error> = Task.detached {
                let package = try TranslationPackage.load(config)
                try InstallerCore(package: package).install(payload: payload, root: root)
            }
            try await install.value
            phase = .ready
            message = "All 24 languages installed. Choose a language in the game."
        } catch {
            fail(error.localizedDescription)
        }
    }

    func retry() async {
        hasStarted = false
        await start()
    }

    func chooseGameFolder() async {
        let panel = NSOpenPanel()
        panel.title = "Choose Stranded"
        panel.message = "Select Stranded.app or the folder containing it."
        panel.prompt = "Choose"
        panel.canChooseDirectories = true
        panel.canChooseFiles = true
        panel.allowsMultipleSelection = false
        guard panel.runModal() == .OK, let here = panel.url else { return }
        guard let found = GameInstallation.resolve(here) else {
            return fail("Choose the original Stranded 0.5.2 application.")
        }
        installation = found
        await retry()
    }

    func launchGame() {
        guard phase == .ready, let installation else { return }
        guard NSWorkspace.shared.open(installation.app) else {
            return fail("Stranded could not open. Launch it from Finder.")
        }
        NSApplication.shared.terminate(nil)
    }

    private func fail(_ detail: String) {
        phase = .failed
        message = detail
    }
}
