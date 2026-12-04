// CCNotify: posts one macOS notification per Claude chat or job (same id replaces the last one).
// A click on the notification, or its "Open" button, opens --url (for example the session deep link
// vscode://anthropic.claude-code/open?session=<id>; only the schemes in allowedSchemes) or, without an
// allowed --url, the --folder in the editor with bundle id --app (default: VS Code).
//   ccnotify post --id <id> [--title <text>] [--body <text>] [--folder <path>] [--url <url>]
//                 [--app <bundle id>] [--sound off]
//   ccnotify remove --id <id>      removes the notification with that id from Notification Center
// Exit codes: 0 done, 2 notifications not allowed, 3 post failed, 64 bad arguments.
import AppKit
import UserNotifications

let defaultEditor = "com.microsoft.VSCode"
let openCategory = "open-target"
// A click opens --url only with one of these schemes: the editors' session links (the EDITORS table in
// hooks/turn_alert.py) and the Notifications page of System Settings (setup's test banner). Any other
// URL, such as file://, is ignored, so a caller cannot make a click open any file or app.
let allowedSchemes: Set<String> = ["vscode", "vscode-insiders", "cursor", "antigravity-ide", "x-apple.systempreferences"]

func fail(_ message: String, _ code: Int32) -> Never {
    FileHandle.standardError.write(Data("ccnotify: \(message)\n".utf8))
    exit(code)
}

func parseOptions(_ args: [String]) -> [String: String] {
    var options = [String: String]()
    var i = 0
    while i + 1 < args.count {
        if args[i].hasPrefix("--") {
            options[String(args[i].dropFirst(2))] = args[i + 1]
            i += 2
        } else {
            i += 1
        }
    }
    return options
}

func openTarget(_ info: [AnyHashable: Any]) {
    if let url = info["url"] as? String, let target = URL(string: url) {
        if let scheme = target.scheme?.lowercased(), allowedSchemes.contains(scheme) {
            NSWorkspace.shared.open(target)
            return
        }
        FileHandle.standardError.write(Data("ccnotify: url scheme not allowed, not opened\n".utf8))
    }
    guard let folder = info["folder"] as? String else { return }
    let bundleID = info["app"] as? String ?? defaultEditor
    guard let appURL = NSWorkspace.shared.urlForApplication(withBundleIdentifier: bundleID) else {
        FileHandle.standardError.write(Data("ccnotify: no app with bundle id \(bundleID)\n".utf8))
        return
    }
    NSWorkspace.shared.open([URL(fileURLWithPath: folder)], withApplicationAt: appURL,
                            configuration: NSWorkspace.OpenConfiguration()) { _, error in
        if let error = error {
            FileHandle.standardError.write(Data("ccnotify: could not open the folder: \(error)\n".utf8))
        }
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate, UNUserNotificationCenterDelegate {
    func applicationDidFinishLaunching(_ notification: Notification) {
        // Set the delegate first, so a click that relaunched the app is delivered.
        UNUserNotificationCenter.current().delegate = self
        // The "Open" button. Registered on every launch, so a relaunch for a click knows it too.
        let open = UNNotificationAction(identifier: "open", title: "Open", options: [.foreground])
        UNUserNotificationCenter.current().setNotificationCategories(
            [UNNotificationCategory(identifier: openCategory, actions: [open], intentIdentifiers: [], options: [])])
        let args = CommandLine.arguments
        if args.count > 1 && args[1] == "post" {
            post(parseOptions(Array(args.dropFirst(2))))
        } else if args.count > 1 && args[1] == "remove" {
            guard let id = parseOptions(Array(args.dropFirst(2)))["id"] else { fail("missing --id", 64) }
            UNUserNotificationCenter.current().removeDeliveredNotifications(withIdentifiers: ["claude-\(id)"])
            DispatchQueue.main.asyncAfter(deadline: .now() + 1) { exit(0) }
        } else {
            // Launched by macOS for a click: wait for didReceive, then quit anyway.
            DispatchQueue.main.asyncAfter(deadline: .now() + 5) { NSApp.terminate(nil) }
        }
    }

    func post(_ options: [String: String]) {
        guard let id = options["id"] else { fail("missing --id", 64) }
        let folder = options["folder"]
        let url = options["url"]
        if folder == nil && url == nil { fail("missing --folder or --url", 64) }
        let center = UNUserNotificationCenter.current()
        center.requestAuthorization(options: [.alert, .sound]) { granted, error in
            if let error = error { fail("authorization error: \(error.localizedDescription)", 2) }
            guard granted else { fail("notifications are not allowed for CCNotify", 2) }

            let content = UNMutableNotificationContent()
            content.title = options["title"] ?? "Claude finished its turn"
            content.body = options["body"] ?? ((folder ?? url ?? "") as NSString).lastPathComponent
            if options["sound"] != "off" {
                content.sound = UNNotificationSound(named: UNNotificationSoundName("Glass.aiff"))
            }
            content.threadIdentifier = id
            content.categoryIdentifier = openCategory
            var info = [String: String]()
            if let folder = folder { info["folder"] = folder }
            if let url = url { info["url"] = url }
            if let app = options["app"] { info["app"] = app }
            content.userInfo = info

            let request = UNNotificationRequest(identifier: "claude-\(id)", content: content, trigger: nil)
            center.add(request) { error in
                if let error = error { fail("post failed: \(error.localizedDescription)", 3) }
                DispatchQueue.main.asyncAfter(deadline: .now() + 1) { exit(0) }
            }
        }
    }

    // Show the banner even while CCNotify itself is running.
    func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification,
                                withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void) {
        completionHandler([.banner, .sound, .list])
    }

    func userNotificationCenter(_ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse,
                                withCompletionHandler completionHandler: @escaping () -> Void) {
        openTarget(response.notification.request.content.userInfo)
        completionHandler()
        DispatchQueue.main.asyncAfter(deadline: .now() + 1) { NSApp.terminate(nil) }
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.accessory)
app.run()
