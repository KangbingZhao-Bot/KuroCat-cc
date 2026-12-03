import CoreFoundation
import Darwin
import Foundation

enum VisibilityCLI: Int32 {
    case show = 1
    case hide = 2

    init?(command: String) {
        switch command {
        case "show": self = .show
        case "hide": self = .hide
        default: return nil
        }
    }

    var visible: Bool { self == .show }

    private static var portName: CFString {
        "com.chanke.kurocat.visibility.\(geteuid())" as CFString
    }

    // The main run loop owns the port and handles requests alongside menu actions.
    static func listen(delegate: AppDelegate) -> CFMessagePort? {
        var context = CFMessagePortContext(
            version: 0, info: Unmanaged.passUnretained(delegate).toOpaque(),
            retain: nil, release: nil, copyDescription: nil
        )
        guard let port = CFMessagePortCreateLocal(nil, portName, { _, message, _, info in
            guard let command = VisibilityCLI(rawValue: message), let info else { return nil }
            let result = Unmanaged<AppDelegate>.fromOpaque(info).takeUnretainedValue()
                .setPetVisibleFromCLI(command.visible)
            return Unmanaged.passRetained(Data([result]) as CFData)
        }, &context, nil) else { return nil }
        guard let source = CFMessagePortCreateRunLoopSource(nil, port, 0) else {
            CFMessagePortInvalidate(port)
            return nil
        }
        CFRunLoopAddSource(CFRunLoopGetMain(), source, CFRunLoopMode.commonModes)
        return port
    }

    func run() -> Int32 {
        guard let port = CFMessagePortCreateRemote(nil, Self.portName) else {
            fputs("No running KuroCat instance with CLI support. Start this build of KuroCat first.\n", stderr)
            return 1
        }

        var reply: Unmanaged<CFData>?
        let status = CFMessagePortSendRequest(port, rawValue, nil, 1, 2, CFRunLoopMode.defaultMode.rawValue, &reply)
        let response = reply.map { $0.takeRetainedValue() as Data }
        guard status == kCFMessagePortSuccess, let response, response.count == 1,
              let result = response.first, result == 0 || result == 3 else {
            fputs("The running KuroCat instance did not acknowledge the visibility command.\n", stderr)
            return 1
        }
        if result == 3 { fputs("Visibility is controlled by OBS-only mode.\n", stderr) }
        return Int32(result)
    }
}
