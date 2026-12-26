// SPDX-License-Identifier: Apache-2.0
import AppKit

struct QuickSwitcherEntry {
    let title: String
    let subtitle: String
    let symbol: String
    let run: () -> Void
}

private final class PaletteSearchField: NSSearchField {
    var onMove: ((Int) -> Void)?
    var onCommit: (() -> Void)?
    var onCancel: (() -> Void)?

    override func keyDown(with event: NSEvent) {
        switch event.keyCode {
        case 125:
            onMove?(1)
        case 126:
            onMove?(-1)
        case 36, 76:
            onCommit?()
        case 53:
            onCancel?()
        default:
            super.keyDown(with: event)
        }
    }
}

final class QuickSwitcherController: NSObject, NSTableViewDataSource, NSTableViewDelegate, NSSearchFieldDelegate {
    private var panel: NSPanel!
    private var searchField: PaletteSearchField!
    private var tableView: NSTableView!
    private var entries: [QuickSwitcherEntry] = []
    private var filtered: [QuickSwitcherEntry] = []

    override init() {
        super.init()
        build()
    }

    private func build() {
        panel = NSPanel(contentRect: NSRect(x: 0, y: 0, width: 440, height: 380),
                        styleMask: [.titled, .closable, .resizable],
                        backing: .buffered, defer: false)
        panel.title = "Go to"
        panel.titleVisibility = .hidden
        panel.titlebarAppearsTransparent = true
        panel.isFloatingPanel = true
        panel.hidesOnDeactivate = true
        panel.isReleasedWhenClosed = false
        panel.isMovableByWindowBackground = true
        panel.minSize = NSSize(width: 360, height: 260)

        let effect = NSVisualEffectView()
        effect.material = .popover
        effect.blendingMode = .behindWindow
        effect.state = .active
        panel.contentView = effect

        searchField = PaletteSearchField()
        searchField.placeholderString = "Go to page or action…"
        searchField.delegate = self
        searchField.translatesAutoresizingMaskIntoConstraints = false
        searchField.focusRingType = .none
        searchField.onMove = { [weak self] delta in self?.moveSelection(delta) }
        searchField.onCommit = { [weak self] in self?.chooseSelected() }
        searchField.onCancel = { [weak self] in self?.panel.close() }

        let scroll = NSScrollView()
        scroll.translatesAutoresizingMaskIntoConstraints = false
        scroll.hasVerticalScroller = true
        scroll.autohidesScrollers = true
        scroll.drawsBackground = false
        scroll.borderType = .noBorder

        tableView = NSTableView()
        tableView.headerView = nil
        tableView.rowHeight = 40
        tableView.intercellSpacing = NSSize(width: 0, height: 2)
        tableView.backgroundColor = .clear
        tableView.style = .sourceList
        tableView.dataSource = self
        tableView.delegate = self
        tableView.target = self
        tableView.doubleAction = #selector(chooseSelected)
        let column = NSTableColumn(identifier: NSUserInterfaceItemIdentifier("main"))
        column.resizingMask = .autoresizingMask
        tableView.addTableColumn(column)
        scroll.documentView = tableView

        effect.addSubview(searchField)
        effect.addSubview(scroll)
        NSLayoutConstraint.activate([
            searchField.topAnchor.constraint(equalTo: effect.topAnchor, constant: 10),
            searchField.leadingAnchor.constraint(equalTo: effect.leadingAnchor, constant: 12),
            searchField.trailingAnchor.constraint(equalTo: effect.trailingAnchor, constant: -12),
            scroll.topAnchor.constraint(equalTo: searchField.bottomAnchor, constant: 8),
            scroll.leadingAnchor.constraint(equalTo: effect.leadingAnchor, constant: 8),
            scroll.trailingAnchor.constraint(equalTo: effect.trailingAnchor, constant: -8),
            scroll.bottomAnchor.constraint(equalTo: effect.bottomAnchor, constant: -8),
        ])
    }

    func show(entries: [QuickSwitcherEntry]) {
        self.entries = entries
        searchField.stringValue = ""
        applyFilter()
        if let parent = NSApp.keyWindow ?? NSApp.mainWindow, parent !== panel {
            let frame = parent.frame
            let size = panel.frame.size
            panel.setFrameOrigin(NSPoint(x: frame.midX - size.width / 2, y: frame.midY - size.height / 2))
        } else {
            panel.center()
        }
        panel.makeKeyAndOrderFront(nil)
        panel.makeFirstResponder(searchField)
        if !filtered.isEmpty {
            tableView.selectRowIndexes(IndexSet(integer: 0), byExtendingSelection: false)
            tableView.scrollRowToVisible(0)
        }
    }

    private func applyFilter() {
        let query = searchField.stringValue.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        filtered = query.isEmpty ? entries : entries.filter {
            $0.title.lowercased().contains(query) || $0.subtitle.lowercased().contains(query)
        }
        tableView.reloadData()
        if !filtered.isEmpty {
            tableView.selectRowIndexes(IndexSet(integer: 0), byExtendingSelection: false)
            tableView.scrollRowToVisible(0)
        }
    }

    func controlTextDidChange(_ obj: Notification) {
        applyFilter()
    }

    private func moveSelection(_ delta: Int) {
        guard !filtered.isEmpty else { return }
        let current = tableView.selectedRow
        let next = max(0, min(filtered.count - 1, current + delta))
        tableView.selectRowIndexes(IndexSet(integer: next), byExtendingSelection: false)
        tableView.scrollRowToVisible(next)
    }

    @objc private func chooseSelected() {
        let row = tableView.selectedRow
        guard row >= 0, row < filtered.count else { return }
        let entry = filtered[row]
        panel.close()
        entry.run()
    }

    func numberOfRows(in tableView: NSTableView) -> Int {
        filtered.count
    }

    func tableView(_ tableView: NSTableView, viewFor tableColumn: NSTableColumn?, row: Int) -> NSView? {
        let entry = filtered[row]
        let identifier = NSUserInterfaceItemIdentifier("palette-cell")
        let cell: NSTableCellView
        if let existing = tableView.makeView(withIdentifier: identifier, owner: nil) as? NSTableCellView {
            cell = existing
        } else {
            cell = NSTableCellView()
            cell.identifier = identifier

            let icon = NSImageView()
            icon.translatesAutoresizingMaskIntoConstraints = false
            icon.imageScaling = .scaleProportionallyDown
            icon.contentTintColor = NSColor.secondaryLabelColor

            let title = NSTextField(labelWithString: "")
            title.translatesAutoresizingMaskIntoConstraints = false
            title.font = NSFont.systemFont(ofSize: 13, weight: .medium)
            title.lineBreakMode = .byTruncatingTail
            title.tag = 1

            let subtitle = NSTextField(labelWithString: "")
            subtitle.translatesAutoresizingMaskIntoConstraints = false
            subtitle.font = NSFont.systemFont(ofSize: 11)
            subtitle.textColor = NSColor.secondaryLabelColor
            subtitle.lineBreakMode = .byTruncatingTail
            subtitle.tag = 2

            let textStack = NSStackView(views: [title, subtitle])
            textStack.orientation = .vertical
            textStack.alignment = .leading
            textStack.spacing = 1
            textStack.translatesAutoresizingMaskIntoConstraints = false

            cell.addSubview(icon)
            cell.addSubview(textStack)
            NSLayoutConstraint.activate([
                icon.leadingAnchor.constraint(equalTo: cell.leadingAnchor, constant: 8),
                icon.centerYAnchor.constraint(equalTo: cell.centerYAnchor),
                icon.widthAnchor.constraint(equalToConstant: 18),
                icon.heightAnchor.constraint(equalToConstant: 18),
                textStack.leadingAnchor.constraint(equalTo: icon.trailingAnchor, constant: 10),
                textStack.trailingAnchor.constraint(lessThanOrEqualTo: cell.trailingAnchor, constant: -8),
                textStack.centerYAnchor.constraint(equalTo: cell.centerYAnchor),
            ])
            cell.imageView = icon
            cell.textField = title
        }
        (cell.viewWithTag(1) as? NSTextField)?.stringValue = entry.title
        (cell.viewWithTag(2) as? NSTextField)?.stringValue = entry.subtitle
        cell.imageView?.image = NSImage(systemSymbolName: entry.symbol, accessibilityDescription: nil)
        return cell
    }
}
