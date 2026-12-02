import Foundation
import Vision

let root = URL(fileURLWithPath: CommandLine.arguments[1]).standardizedFileURL
let images = FileManager.default.enumerator(at: root, includingPropertiesForKeys: nil)!
let supported: Set<String> = ["png", "webp", "jpg", "jpeg"]
for case let url as URL in images where supported.contains(url.pathExtension.lowercased()) {
    let request = VNRecognizeTextRequest()
    request.usesCPUOnly = true
    request.recognitionLevel = .fast
    let relative = String(url.path.dropFirst(root.path.count + 1))
    var record: [String: Any] = ["path": relative]
    do {
        try VNImageRequestHandler(url: url).perform([request])
        record["results"] = (request.results ?? []).compactMap {
            $0.topCandidates(1).first.map { ["text": $0.string, "confidence": $0.confidence] }
        }
    } catch {
        record["error"] = String(describing: error)
    }
    let data = try JSONSerialization.data(withJSONObject: record, options: [.sortedKeys])
    FileHandle.standardOutput.write(data + Data([10]))
}
