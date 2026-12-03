import CryptoKit
import Foundation
import Testing
@testable import StrandedTranslationInstaller

struct InstallerCoreTests {
    private func fixture(_ check: (URL, URL, URL, InstallerCore) throws -> Void) throws {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: folder) }
        let game = folder.appendingPathComponent("game")
        let payload = folder.appendingPathComponent("payload")
        try put("fake archive", game.appendingPathComponent("archive.rpa"))
        try put("official script", game.appendingPathComponent("main.rpy"))
        try put("other mod", game.appendingPathComponent("tl/official/original.rpy"))
        try put("game image sentinel", game.appendingPathComponent("untouched.webp"))
        try put("localized script", payload.appendingPathComponent("main.rpy"))
        try put("new translation", payload.appendingPathComponent("tl/vnr_es/translation.rpy"))

        let expected = TranslationPackage(
            schemaVersion: 1, gameVersion: "0.5.2", revision: hash("release"),
            languageCodes: ["vnr_es"], archiveSHA256: hash("fake archive"),
            files: [
                .init(path: "main.rpy", sha256: hash("localized script"), originalSHA256: hash("official script")),
                .init(path: "tl/vnr_es/translation.rpy", sha256: hash("new translation"), originalSHA256: nil),
            ]
        )
        try check(folder, game, payload, InstallerCore(package: expected))
    }

    @Test func testInstallAndRepeat() throws {
        try fixture { root, game, payload, core in
            try core.install(payload: payload, root: root)
            #expect(try get(game.appendingPathComponent("main.rpy")) == "localized script")
            #expect(try get(game.appendingPathComponent("tl/vnr_es/translation.rpy")) == "new translation")
            #expect(try get(game.appendingPathComponent("tl/official/original.rpy")) == "other mod")
            #expect(try get(game.appendingPathComponent("untouched.webp")) == "game image sentinel")
            try core.install(payload: payload, root: root) { _ in Issue.record("An unchanged repeat wrote a file") }
        }
    }

    @Test func testRollbackAfterReplacingAndAddingFiles() throws {
        try fixture { root, game, payload, core in
            expectFailure("Injected failure") {
                try core.install(payload: payload, root: root) { count in
                    if count == 2 { throw InstallFailure("Injected failure") }
                }
            }
            #expect(try get(game.appendingPathComponent("main.rpy")) == "official script")
            #expect(!(FileManager.default.fileExists(atPath: game.appendingPathComponent("tl/vnr_es/translation.rpy").path)))
            #expect(!(FileManager.default.fileExists(atPath: root.appendingPathComponent(InstallerCore.transactionName).path)))
            try core.install(payload: payload, root: root)
            #expect(try get(game.appendingPathComponent("main.rpy")) == "localized script")
        }
    }

    @Test func testRestartRecoversInterruptedTransaction() throws {
        try fixture { root, game, payload, core in
            let transaction = root.appendingPathComponent(InstallerCore.transactionName)
            try put("official script", transaction.appendingPathComponent("before/main.rpy"))
            try put("localized script", game.appendingPathComponent("main.rpy"))
            let plan = ["revision": core.package.revision, "paths": ["main.rpy", "tl/vnr_es/translation.rpy"]] as [String: Any]
            try JSONSerialization.data(withJSONObject: plan).write(to: transaction.appendingPathComponent("journal.json"))
            var count = 0
            try core.install(payload: payload, root: root) { count = $0 }
            #expect(count == 2)
            #expect(try get(game.appendingPathComponent("main.rpy")) == "localized script")
        }
    }

    @Test func testForeignOrLinkedFileStopsBeforeWrites() throws {
        try fixture { root, game, payload, core in
            let stock = game.appendingPathComponent("main.rpy")
            let foreign = game.appendingPathComponent("tl/vnr_es/translation.rpy")
            try put("third-party translation", foreign)
            expectFailure("modified or missing file") {
                try core.install(payload: payload, root: root)
            }
            #expect(try get(stock) == "official script")
            try FileManager.default.removeItem(at: foreign)
            let competing = foreign.deletingLastPathComponent().appendingPathComponent("translation.rpyc")
            try put("other compiled mod", competing)
            expectFailure("Another script already uses this path") {
                try core.install(payload: payload, root: root)
            }
            try FileManager.default.removeItem(at: competing)
            try FileManager.default.createSymbolicLink(at: foreign, withDestinationURL: stock)
            expectFailure("Unexpected file or link") {
                try core.install(payload: payload, root: root)
            }
            #expect(try get(stock) == "official script")
        }
    }

    private func expectFailure(_ message: String, _ body: () throws -> Void) {
        do {
            try body()
            Issue.record("Expected failure: \(message)")
        } catch {
            #expect(error.localizedDescription.contains(message))
        }
    }

    private func hash(_ text: String) -> String {
        SHA256.hash(data: Data(text.utf8)).map { String(format: "%02x", $0) }.joined()
    }

    private func put(_ text: String, _ file: URL) throws {
        try FileManager.default.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
        try Data(text.utf8).write(to: file)
    }

    private func get(_ file: URL) throws -> String {
        try String(contentsOf: file, encoding: .utf8)
    }
}
