// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "StrandedTranslationInstaller",
    platforms: [.macOS(.v14)],
    products: [.executable(name: "StrandedTranslationInstaller", targets: ["StrandedTranslationInstaller"])],
    targets: [
        .executableTarget(name: "StrandedTranslationInstaller"),
        .testTarget(name: "StrandedTranslationInstallerTests", dependencies: ["StrandedTranslationInstaller"]),
    ]
)
