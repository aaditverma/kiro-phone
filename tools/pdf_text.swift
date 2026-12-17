// Kiro Phone: a text copy of a PDF sent from the phone, for Kiro, which can't open PDFs itself.
//   pdf_text <file.pdf> <out.txt> <picture prefix>
// Writes each page's text into out.txt under "--- page N ---". A page with no text (a scan) is saved as a
// picture, <picture prefix>-page-N.png, and its place in out.txt names it (20 pictures at most). Prints the
// number of pages. Exit 2: not a PDF it can read (or locked with a password); exit 3: couldn't write.
// Uses macOS's own PDFKit; nothing to install. Built by server.py into ~/Library/Caches/kiro-phone/pdf_text
// the first time it's needed, and again when this file changes.
import AppKit
import Foundation
import PDFKit

let args = CommandLine.arguments
guard args.count == 4, let doc = PDFDocument(url: URL(fileURLWithPath: args[1])), !doc.isLocked else {
    FileHandle.standardError.write("pdf_text: can't read that PDF\n".data(using: .utf8)!)
    exit(2)
}
var out = ""
var pictures = 0
for i in 0..<doc.pageCount {
    guard let page = doc.page(at: i) else { continue }
    out += "--- page \(i + 1) ---\n"
    let words = (page.string ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
    if !words.isEmpty {
        out += words + "\n\n"
        continue
    }
    if pictures < 20 {
        let image = page.thumbnail(of: NSSize(width: 1600, height: 1600), for: .mediaBox)
        let name = "\(args[3])-page-\(i + 1).png"
        if let tiff = image.tiffRepresentation, let rep = NSBitmapImageRep(data: tiff),
           let png = rep.representation(using: .png, properties: [:]),
           (try? png.write(to: URL(fileURLWithPath: name), options: .withoutOverwriting)) != nil {
            out += "(No text on this page. It is saved as a picture beside this file: \((name as NSString).lastPathComponent))\n\n"
            pictures += 1
            continue
        }
    }
    out += "(No text on this page.)\n\n"
}
do {
    try out.write(toFile: args[2], atomically: true, encoding: .utf8)
} catch {
    FileHandle.standardError.write("pdf_text: can't write the text copy\n".data(using: .utf8)!)
    exit(3)
}
print(doc.pageCount)
