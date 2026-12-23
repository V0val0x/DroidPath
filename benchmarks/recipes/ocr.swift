import Vision
import AppKit
let data = FileHandle.standardInput.readDataToEndOfFile()
let request = VNRecognizeTextRequest()
request.recognitionLevel = .accurate
request.usesLanguageCorrection = false
try! VNImageRequestHandler(data: data, options: [:]).perform([request])
for o in request.results ?? [] { print(o.topCandidates(1).first?.string ?? "") }
