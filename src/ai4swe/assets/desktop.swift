import AppKit
import Foundation

final class DeskDelegate: NSObject, NSApplicationDelegate {
    let root = URL(fileURLWithPath: CommandLine.arguments[1])
    var window: NSWindow!
    var editors: [String: NSTextField] = [:]
    var initial: [String: String] = [:]
    let status = NSTextField(labelWithString: "Unsaved")

    func applicationDidFinishLaunching(_ notification: Notification) {
        initial = (try? JSONSerialization.jsonObject(with: Data(contentsOf: root.appendingPathComponent("initial.json")))) as? [String: String] ?? [:]
        window = NSWindow(contentRect: NSRect(x: 200, y: 200, width: 740, height: 440),
                          styleMask: [.titled, .closable, .miniaturizable], backing: .buffered, defer: false)
        window.title = CommandLine.arguments[2]
        for (i, key) in ["title", "body", "filename", "folder"].enumerated() {
            let y = CGFloat(355 - i * 75)
            let label = NSTextField(labelWithString: key)
            label.frame = NSRect(x: 25, y: y, width: 110, height: 25)
            let field = NSTextField(string: initial[key] ?? "")
            field.frame = NSRect(x: 145, y: y, width: 560, height: 32)
            field.setAccessibilityIdentifier(key)
            field.setAccessibilityLabel(key)
            field.setAccessibilityHelp(key)
            window.contentView!.addSubview(label)
            window.contentView!.addSubview(field)
            editors[key] = field
        }
        let save = NSButton(title: "Save", target: self, action: #selector(saveDocument))
        save.frame = NSRect(x: 145, y: 30, width: 120, height: 38)
        status.frame = NSRect(x: 280, y: 35, width: 420, height: 25)
        window.contentView!.addSubview(save)
        window.contentView!.addSubview(status)
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        try? Data().write(to: root.appendingPathComponent("ready"))
    }

    @objc func saveDocument() {
        var state = initial
        for (key, editor) in editors { state[key] = editor.stringValue }
        let folder = state["folder"]!, file = state["filename"]!
        guard folder.range(of: "^[A-Za-z0-9_-]+$", options: .regularExpression) != nil,
              file.range(of: "^[A-Za-z0-9_.-]+\\.txt$", options: .regularExpression) != nil else {
            status.stringValue = "Save failed: invalid path"; return
        }
        do {
            let workspace = root.appendingPathComponent("workspace")
            let directory = workspace.appendingPathComponent(folder)
            try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
            let target = directory.appendingPathComponent(file)
            try (state["title"]! + "\n" + state["body"]!).write(to: target, atomically: true, encoding: .utf8)
            let old = workspace.appendingPathComponent(initial["folder"]!).appendingPathComponent(initial["filename"]!)
            if old != target && FileManager.default.fileExists(atPath: old.path) { try FileManager.default.removeItem(at: old) }
            try JSONSerialization.data(withJSONObject: state, options: [.sortedKeys]).write(to: root.appendingPathComponent("state.json"), options: .atomic)
            status.stringValue = "Saved successfully"
        } catch { status.stringValue = "Save failed" }
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
}
let app = NSApplication.shared
let delegate = DeskDelegate()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
