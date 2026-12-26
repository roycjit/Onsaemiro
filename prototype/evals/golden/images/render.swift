// SPDX-License-Identifier: Apache-2.0
import AppKit
import Foundation

struct Page {
    let name: String
    let title: String
    let lines: [String]
}

let pages: [Page] = [
    Page(
        name: "fp-001.png",
        title: "Negotiation Notes: Dealing with a Big Ego",
        lines: [
            "Labels: 'It sounds like you have a lot on your plate.'",
            "Mirroring: repeat the last few words to show you are listening.",
            "Accusation audit: name their concerns before they raise them.",
            "Dynamic silence: pause and let the other person fill the gap.",
        ]
    ),
    Page(
        name: "fp-002.png",
        title: "Workshop: Gutes Feedback geben",
        lines: [
            "Beginne mit einer konkreten Beobachtung.",
            "Beschreibe die Wirkung, nicht die Absicht.",
            "Frage zuerst, wie die Person die Situation sieht.",
            "Einigt euch auf einen nächsten kleinen Schritt.",
        ]
    ),
    Page(
        name: "fp-003.png",
        title: "Booking confirmation - Casa Lisboa",
        lines: [
            "Hotel: Casa Lisboa, Lisbon",
            "Check-in: 3 May",
            "Check-out: 7 May",
            "Room: Double room with breakfast included",
            "Airport transfer can be booked at reception",
        ]
    ),
    Page(
        name: "fp-004.png",
        title: "Prompt pattern: extraction first, answer second",
        lines: [
            "Ask the model to list relevant facts before writing the answer.",
            "Keep each extracted fact short and tied to its source.",
            "Say 'not found' when the notes do not contain the answer.",
            "Keep the final answer under three sentences.",
        ]
    ),
]

let outputDir = CommandLine.arguments.count > 1 ? CommandLine.arguments[1] : "."
let width: CGFloat = 1200
let height: CGFloat = 900

func draw(_ page: Page) throws {
    let rep = NSBitmapImageRep(
        bitmapDataPlanes: nil,
        pixelsWide: Int(width),
        pixelsHigh: Int(height),
        bitsPerSample: 8,
        samplesPerPixel: 4,
        hasAlpha: true,
        isPlanar: false,
        colorSpaceName: .deviceRGB,
        bytesPerRow: 0,
        bitsPerPixel: 0
    )!
    rep.size = NSSize(width: width, height: height)
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
    NSColor.white.setFill()
    NSRect(x: 0, y: 0, width: width, height: height).fill()

    let titleAttrs: [NSAttributedString.Key: Any] = [
        .font: NSFont.boldSystemFont(ofSize: 46),
        .foregroundColor: NSColor.black,
    ]
    let bodyAttrs: [NSAttributedString.Key: Any] = [
        .font: NSFont.systemFont(ofSize: 34),
        .foregroundColor: NSColor.black,
    ]
    let paragraph = NSMutableParagraphStyle()
    paragraph.lineSpacing = 8
    let bodyParagraph = NSMutableParagraphStyle()
    bodyParagraph.lineSpacing = 10
    bodyParagraph.paragraphSpacing = 18

    let titleRect = NSRect(x: 70, y: Int(height) - 190, width: Int(width) - 140, height: 120)
    (page.title as NSString).draw(in: titleRect, withAttributes: titleAttrs)

    var y = Int(height) - 250
    for line in page.lines {
        let text = "• " + line
        let attrs = NSAttributedString(string: text, attributes: bodyAttrs.merging([.paragraphStyle: bodyParagraph]) { _, new in new })
        let contentWidth = Double(width) - 160
        let bounding = attrs.boundingRect(with: NSSize(width: contentWidth, height: 1000),
                                          options: [.usesLineFragmentOrigin, .usesFontLeading])
        let boxHeight = Double(bounding.height)
        let boxY = Double(y) - boxHeight
        let rect = NSRect(x: 80, y: boxY, width: contentWidth, height: boxHeight)
        attrs.draw(with: rect, options: [.usesLineFragmentOrigin, .usesFontLeading])
        y -= Int(boxHeight) + 30
    }
    NSGraphicsContext.restoreGraphicsState()
    guard let data = rep.representation(using: .png, properties: [:]) else {
        throw NSError(domain: "render", code: 1)
    }
    let url = URL(fileURLWithPath: outputDir).appendingPathComponent(page.name)
    try data.write(to: url)
    print("wrote \(url.path)")
}

for page in pages {
    try draw(page)
}
