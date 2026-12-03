import CryptoKit
import Darwin
import Foundation

struct GameInstallation: Sendable {
    let app: URL
    var root: URL { app.appendingPathComponent("Contents/Resources/autorun", isDirectory: true) }

    static func resolve(_ selected: URL) -> Self? {
        for candidate in [selected, selected.appendingPathComponent("Stranded.app")] {
            let url = candidate.resolvingSymlinksInPath().standardizedFileURL
            guard url.pathExtension == "app",
                  let game = Bundle(url: url),
                  game.infoDictionary?["CFBundleExecutable"] as? String == "Stranded",
                  game.infoDictionary?["CFBundleShortVersionString"] as? String == "0.5.2"
            else { continue }
            return Self(app: url)
        }
        return nil
    }

    static func detect(near installer: URL) -> Self? {
        let home = FileManager.default.homeDirectoryForCurrentUser
        return [installer.deletingLastPathComponent(), URL(fileURLWithPath: "/Applications"),
                home.appendingPathComponent("Applications"), home.appendingPathComponent("Downloads")]
            .lazy.compactMap(resolve).first
    }
}

struct TranslationPackage: Decodable, Sendable {
    struct Entry: Decodable, Sendable {
        let path: String
        let sha256: String
        let originalSHA256: String?
    }

    let schemaVersion: Int
    let gameVersion: String
    let revision: String
    let languageCodes: [String]
    let archiveSHA256: String
    let files: [Entry]

    static func load(_ url: URL) throws -> Self {
        let package = try JSONDecoder().decode(Self.self, from: Data(contentsOf: url))
        let locales = Set(package.languageCodes)
        guard package.schemaVersion == 1, package.gameVersion == "0.5.2",
              locales.count == 24, package.languageCodes.count == 24, !package.files.isEmpty,
              Set(package.files.map { $0.path.lowercased() }).count == package.files.count,
              sha(package.archiveSHA256), sha(package.revision),
              package.files.allSatisfy({ allowed($0.path, locales) && sha($0.sha256)
                  && ($0.originalSHA256.map(sha) ?? true) })
        else { throw InstallFailure("The installer package manifest is invalid.") }
        return package
    }

    private static func sha(_ value: String) -> Bool {
        value.range(of: "^[a-f0-9]{64}$", options: .regularExpression) != nil
    }

    private static func allowed(_ path: String, _ locales: Set<String>) -> Bool {
        let parts = path.split(separator: "/", omittingEmptySubsequences: false)
        guard let name = parts.last, path.range(of: "^[A-Za-z0-9_./-]+$", options: .regularExpression) != nil,
              parts.allSatisfy({ !$0.isEmpty && $0 != "." && $0 != ".." }) else { return false }
        if parts.count == 1 {
            return name.hasSuffix(".rpy")
        }
        if parts.count == 3 && parts[0] == "tl" {
            return locales.contains(String(parts[1])) && name.hasSuffix(".rpy")
        }
        if parts.count == 3 && parts[0] == "font" && parts[1] == "vnr" {
            return name.hasSuffix(".ttf") || name.hasSuffix(".otf") || name.hasSuffix("-OFL.txt")
        }
        return false
    }
}

struct InstallFailure: LocalizedError {
    let errorDescription: String?
    init(_ message: String) { errorDescription = message }
}

struct InstallerCore {
    private struct Journal: Codable {
        let revision: String
        let paths: [String]
    }

    let package: TranslationPackage
    private let manager = FileManager.default
    static let transactionName = ".vnrevival-stranded-transaction"

    func install(payload: URL, root: URL, afterWrite: ((Int) throws -> Void)? = nil) throws {
        let game = root.appendingPathComponent("game", isDirectory: true)
        guard try kind(root) == .typeDirectory, try kind(game) == .typeDirectory else {
            throw InstallFailure("The Stranded game folder is missing or is a link.")
        }
        let lockURL = root.appendingPathComponent(".vnrevival-stranded.lock")
        let fd = Darwin.open(lockURL.path, O_CREAT | O_RDWR | O_NOFOLLOW | O_NONBLOCK, 0o600)
        guard fd >= 0 else {
            throw InstallFailure("The game folder is not writable or the installation lock is invalid.")
        }
        defer { Darwin.close(fd) }
        var lockStat = stat()
        guard fstat(fd, &lockStat) == 0, lockStat.st_mode & S_IFMT == S_IFREG,
              flock(fd, LOCK_EX | LOCK_NB) == 0 else {
            throw InstallFailure("Another installer is using this game folder.")
        }
        guard try fingerprint("archive.rpa", under: game) == package.archiveSHA256 else {
            throw InstallFailure("This installer requires the original Stranded 0.5.2 game archive.")
        }

        let transaction = root.appendingPathComponent(Self.transactionName)
        if try kind(transaction) != nil {
            try recover(transaction, game: game)
        }

        var changes: [TranslationPackage.Entry] = []
        for entry in package.files {
            guard try fingerprint(entry.path, under: payload) == entry.sha256 else {
                throw InstallFailure("The installer payload is damaged: \(entry.path).")
            }
            let present = try fingerprint(entry.path, under: game)
            if entry.path.hasSuffix(".rpy") {
                let alternate = String(entry.path.dropLast(4)) + "_ren.py"
                guard try fingerprint(alternate, under: game) == nil,
                      try (present != nil || fingerprint(entry.path + "c", under: game) == nil) else {
                    throw InstallFailure("Another script already uses this path: \(entry.path).")
                }
            }
            if present == entry.sha256 { continue }
            guard present == entry.originalSHA256 else {
                throw InstallFailure("The game has a modified or missing file: \(entry.path).")
            }
            changes.append(entry)
        }
        guard !changes.isEmpty else { return }

        let stage = root.appendingPathComponent(".vnrevival-stranded-stage-\(UUID().uuidString)")
        try manager.createDirectory(at: stage, withIntermediateDirectories: false)
        defer { try? manager.removeItem(at: stage) }
        let journal = Journal(revision: package.revision, paths: changes.map(\.path))
        for entry in changes {
            try copy(entry.path, from: payload, to: stage.appendingPathComponent("new"), expecting: entry.sha256)
            if let original = entry.originalSHA256 {
                try copy(entry.path, from: game, to: stage.appendingPathComponent("before"), expecting: original)
            }
        }
        try JSONEncoder().encode(journal).write(to: stage.appendingPathComponent("journal.json"), options: .atomic)
        try manager.moveItem(at: stage, to: transaction)
        do {
            for (index, entry) in changes.enumerated() {
                guard try fingerprint(entry.path, under: game) == entry.originalSHA256 else {
                    throw InstallFailure("A game file changed during installation: \(entry.path).")
                }
                try replace(entry.path, in: game, from: transaction.appendingPathComponent("new"))
                try afterWrite?(index + 1)
            }
            for entry in changes {
                guard try fingerprint(entry.path, under: game) == entry.sha256 else {
                    throw InstallFailure("Installed file verification failed: \(entry.path).")
                }
            }
            try finish(transaction)
        } catch {
            do { try recover(transaction, game: game) }
            catch let rollback {
                throw InstallFailure("\(error.localizedDescription) Recovery retained: \(rollback.localizedDescription)")
            }
            throw error
        }
    }

    private func recover(_ transaction: URL, game: URL) throws {
        let plan = transaction.appendingPathComponent("journal.json")
        guard try kind(transaction) == .typeDirectory, try kind(plan) == .typeRegular else {
            throw InstallFailure("The rollback directory is invalid.")
        }
        let journal = try JSONDecoder().decode(Journal.self, from: Data(contentsOf: plan))
        let entries = Dictionary(uniqueKeysWithValues: package.files.map { ($0.path, $0) })
        guard journal.revision == package.revision, !journal.paths.isEmpty,
              Set(journal.paths).count == journal.paths.count else {
            throw InstallFailure("Use the matching VN Revival installer to recover the unfinished installation.")
        }
        let backup = transaction.appendingPathComponent("before")
        var pending: [TranslationPackage.Entry] = []
        for path in journal.paths {
            guard let entry = entries[path] else { throw InstallFailure("Unrecognized rollback path: \(path).") }
            let present = try fingerprint(path, under: game)
            if present == entry.originalSHA256 { continue }
            guard present == entry.sha256 else {
                throw InstallFailure("A file changed after installation stopped: \(path).")
            }
            if let original = entry.originalSHA256 {
                guard try fingerprint(path, under: backup) == original else {
                    throw InstallFailure("The original backup did not verify: \(path).")
                }
            }
            pending.append(entry)
        }
        for entry in pending.reversed() {
            if entry.originalSHA256 != nil {
                try replace(entry.path, in: game, from: backup)
            } else {
                try manager.removeItem(at: game.appendingPathComponent(entry.path))
            }
        }
        try finish(transaction)
    }

    private func finish(_ transaction: URL) throws {
        let finished = transaction.deletingLastPathComponent()
            .appendingPathComponent(".vnrevival-stranded-finished-\(UUID().uuidString)")
        try manager.moveItem(at: transaction, to: finished)
        try? manager.removeItem(at: finished)
    }

    private func copy(_ path: String, from source: URL, to destination: URL, expecting digest: String) throws {
        let target = destination.appendingPathComponent(path)
        try manager.createDirectory(at: target.deletingLastPathComponent(), withIntermediateDirectories: true)
        try manager.copyItem(at: source.appendingPathComponent(path), to: target)
        guard try fingerprint(path, under: destination) == digest else {
            throw InstallFailure("Staged file verification failed: \(path).")
        }
    }

    private func replace(_ path: String, in destination: URL, from source: URL) throws {
        let target = destination.appendingPathComponent(path)
        try manager.createDirectory(at: target.deletingLastPathComponent(), withIntermediateDirectories: true)
        guard rename(source.appendingPathComponent(path).path, target.path) == 0 else {
            throw POSIXError(POSIXErrorCode(rawValue: errno) ?? .EIO)
        }
    }

    private func kind(_ url: URL) throws -> FileAttributeType? {
        var attributes = stat()
        guard lstat(url.path, &attributes) == 0 else {
            let failure = errno
            if failure == ENOENT { return nil }
            throw POSIXError(POSIXErrorCode(rawValue: failure) ?? .EIO)
        }
        switch attributes.st_mode & S_IFMT {
        case S_IFDIR: return .typeDirectory
        case S_IFREG: return .typeRegular
        case S_IFLNK: return .typeSymbolicLink
        default: return .typeUnknown
        }
    }

    private func fingerprint(_ path: String, under root: URL) throws -> String? {
        let parts = path.split(separator: "/")
        var current = root
        guard let rootType = try kind(root) else { return nil }
        guard rootType == .typeDirectory else { throw InstallFailure("Invalid folder: \(root.path).") }
        for (index, part) in parts.enumerated() {
            current.appendPathComponent(String(part))
            guard let fileType = try kind(current) else { return nil }
            let expected: FileAttributeType = index == parts.count - 1 ? .typeRegular : .typeDirectory
            guard fileType == expected else { throw InstallFailure("Unexpected file or link: \(current.path).") }
        }
        let file = try FileHandle(forReadingFrom: current)
        defer { try? file.close() }
        var digest = SHA256()
        while let data = try file.read(upToCount: 1024 * 1024), !data.isEmpty {
            digest.update(data: data)
        }
        return digest.finalize().map { String(format: "%02x", $0) }.joined()
    }
}
