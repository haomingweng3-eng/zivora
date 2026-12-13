import AppKit
import SQLite3

// The desktop companion reads only lifecycle fields, never message or file contents.
final class Activity {
    var db: OpaquePointer?
    var lastTurn = ""
    var mode = "idle"
    var until = Date.distantPast
    init(_ path: String) {
        sqlite3_open_v2(path, &db, SQLITE_OPEN_READONLY, nil)
    }
    deinit { sqlite3_close(db) }
    func refresh() {
        var q: OpaquePointer?
        guard sqlite3_prepare_v2(db, """
            SELECT turn_id,status,steps FROM runs
            ORDER BY (status='running') DESC, started_at DESC LIMIT 1
            """, -1, &q, nil) == SQLITE_OK else { return }
        defer { sqlite3_finalize(q) }
        guard sqlite3_step(q) == SQLITE_ROW else { return }
        let turn = String(cString: sqlite3_column_text(q,0))
        let state = String(cString: sqlite3_column_text(q,1))
        if state == "running" {
            mode = sqlite3_column_int(q,2) > 0 ? "working" : "thinking"
        } else if state == "waiting" {
            mode = "waiting"
        } else if ["error","rejected","interrupted"].contains(state) && lastTurn == turn && ["thinking","working","waiting"].contains(mode) {
            mode = "blocked"
            until = Date().addingTimeInterval(6)
        } else if lastTurn == turn && ["thinking","working","waiting"].contains(mode) && state == "completed" {
            mode = "done"
            until = Date().addingTimeInterval(2.2)
        } else if Date() > until || lastTurn != turn { mode = "idle" }
        lastTurn = turn
    }
}

final class Whale: NSView {
    let activity = Activity(CommandLine.arguments.dropFirst().first ?? NSHomeDirectory() + "/.orca/demo-data/openmuse.db")
    var nextBlink = 2.2
    var blink = -1.0
    var t = 0.0
    var hover = false
    var start = ProcessInfo.processInfo.systemUptime
    var down = NSPoint.zero
    var dragged = false
    override var isFlipped: Bool { true }
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
    override func mouseDown(with event:NSEvent) {
        down = NSEvent.mouseLocation
        dragged = false
    }
    override func mouseDragged(with event:NSEvent) {
        let pt = NSEvent.mouseLocation
        if !dragged && hypot(pt.x-down.x,pt.y-down.y)<3 { return }
        dragged = true
        if let window {
            var frame = window.frame
            frame.origin.x += pt.x-down.x
            frame.origin.y += pt.y-down.y
            window.setFrame(frame,display:true)
        }
        down = pt
    }
    override func mouseUp(with event:NSEvent) {
        if dragged { window?.saveFrame(usingName:"ZivoraMini"); return }
        NSWorkspace.shared.open(URL(string:"http://127.0.0.1:18875/")!)
    }
    override func rightMouseDown(with event:NSEvent) {
        let menu = NSMenu()
        let label = ["thinking":"思考中","working":"正在执行","waiting":"等待你确认","done":"已完成","blocked":"任务受阻"][activity.mode] ?? "待命"
        menu.addItem(withTitle:"Mini · "+label,action:nil,keyEquivalent:"")
        menu.addItem(.separator())
        menu.addItem(withTitle:"退出桌宠",action:#selector(NSApplication.terminate(_:)),keyEquivalent:"")
        NSMenu.popUpContextMenu(menu,with:event,for:self)
    }
    // Smooth changes of pose independently of the phase of the swimming cycle.
    var tilt = 0.0, rise = 0.0, gaze = 0.0, turn = 0.0, flap = 0.0, effort = 0.0
    var stroke = 0.0, previous = 0.0, focus = 0.0, done = 0.0, waiting = 0.0
    var blocked = 0.0, bounce = 0.0, velocity = 0.0
    var previousMode = "idle"
    var entered = 0.0, celebration = 0.0, glide = 1.0
    var still: Bool { NSWorkspace.shared.accessibilityDisplayShouldReduceMotion }
    func tick() {
        t = ProcessInfo.processInfo.systemUptime - start
        let dt = min(0.1,t-previous)
        previous = t
        hover = window.map { $0.frame.contains(NSEvent.mouseLocation) } ?? false
        if t > nextBlink {
            blink = t
            nextBlink = t + Double.random(in:3.2...7.8)
        }
        let k = still ? 1 : 1-exp(-dt*8)
        func follow(_ x: inout Double, _ goal:Double) { x += (goal-x)*k }
        let mode = activity.mode
        if previousMode != mode {
            velocity = mode == "done" ? -168 : mode == "blocked" ? 84 : -32
            entered = t
            previousMode = mode
        }
        if still { velocity = 0; bounce = 0 }
        // Integrate in short steps after frame gaps to avoid unstable overshoot.
        let steps = max(1,Int(ceil(dt*120)))
        for _ in 0..<steps {
            velocity -= (135*bounce + 9*velocity)*dt/Double(steps)
            bounce += velocity*dt/Double(steps)
        }
        follow(&blocked,mode == "blocked" ? 1 : 0)
        follow(&focus,mode == "thinking" ? 1 : 0)
        follow(&waiting,mode == "waiting" ? 1 : 0)
        follow(&effort,mode == "working" ? 1 : 0)
        follow(&done,mode == "done" ? 1 : 0)
        let age = max(0,t-entered)
        celebration = still ? 0 : done*exp(-age*2.2)
        let beat = age.truncatingRemainder(dividingBy:2.8)
        follow(&glide,mode == "working" && beat > 1.16 ? 0.12 : 1)
        stroke += dt*(1.75+5.4*effort*glide+4*celebration)
        let wave = still ? 0 : sin(stroke)
        let lift = still ? 0 : sin(stroke-1.1)
        let look = hover && !still ? 1.0 : 0
        follow(&turn,min(1,0.12+blocked*0.72+waiting*0.88+look*0.82+focus*0.23+done*0.56))
        follow(&tilt,12*blocked-18*focus+16*effort-10*waiting-7*look+wave*(2+effort*glide*6+celebration*15))
        follow(&rise,6*blocked+lift*(2+effort*glide*3+celebration*6)-look*3)
        follow(&gaze,8*blocked-13*focus+5*effort-3*look)
        follow(&flap,-0.6*blocked+waiting*0.95+focus*0.24+done*0.6+wave*(0.09+0.55*effort*glide+0.38*celebration))
        needsDisplay = true
    }
    override func draw(_ dirtyRect:NSRect) {
        let ctx = NSGraphicsContext.current!.cgContext
        let phase = still ? 0 : sin(stroke)
        let sweep = phase*(8+20*effort*glide) - 36*effort - 18*waiting
        let sx = 0.401 * (1+0.055*effort-0.10*turn)
        ctx.saveGState()
        ctx.translateBy(x:bounds.midX,y:bounds.midY+rise+bounce)
        ctx.rotate(by:tilt * .pi/180)
        ctx.scaleBy(x:sx,y:0.401*(1-0.23*blocked-bounce*0.009-0.11*effort+0.03*phase))
        ctx.translateBy(x:-130-13*turn,y:-107.5)
        let ink = NSColor(calibratedRed:0.215,green:0.247,blue:0.278,alpha:1)
        let ivory = NSColor(calibratedRed:1,green:0.959,blue:0.895,alpha:1)
        let finInk = NSColor(calibratedRed:0.155,green:0.184,blue:0.211,alpha:1)
        func flipper(_ x:Double,_ y:Double,_ rotation:Double,_ length:Double) {
            ctx.saveGState()
            ctx.translateBy(x:x,y:y)
            ctx.rotate(by:rotation)
            let fin = NSBezierPath()
            fin.move(to:.init(x:-16,y:0))
            fin.curve(to:.init(x:6,y:length),controlPoint1:.init(x:-24,y:29),controlPoint2:.init(x:-7,y:length+7))
            fin.curve(to:.init(x:15,y:-1),controlPoint1:.init(x:21,y:length-5),controlPoint2:.init(x:26,y:13))
            fin.curve(to:.init(x:-16,y:0),controlPoint1:.init(x:7,y:-14),controlPoint2:.init(x:-9,y:-10))
            finInk.setFill()
            fin.fill()
            ctx.restoreGState()
        }
        flipper(185+41*turn,149,-0.4-flap,42+turn*13)
        let tail = 18+39*turn
        let back = NSBezierPath()
        back.move(to:.init(x:tail,y:174+sweep))
        func curve(_ a:Double,_ b:Double,_ c:Double,_ d:Double,_ x:Double,_ y:Double) {
            back.curve(to:.init(x:x,y:y),controlPoint1:.init(x:a,y:b),controlPoint2:.init(x:c,y:d))
        }
        curve(tail+16,127+sweep,60+22*turn,83,99+28*turn,66)
        curve(99+28*turn,46,90+41*turn,37,81+53*turn,28)
        curve(68+55*turn,9,125+30*turn,7,168+10*turn,50)
        curve(221,51,261,103,240,149)
        curve(216,197,160,215,113,200)
        curve(83,190,tail+37,165+sweep,tail+6,181+sweep)
        curve(tail+1,184+sweep,tail-3,182+sweep,tail,174+sweep)
        back.close()
        ink.setFill()
        back.fill()
        ctx.saveGState()
        back.addClip()
        let belly = NSBezierPath()
        belly.move(to:.init(x:tail+5,y:183+sweep))
        belly.curve(to:.init(x:166,y:143),controlPoint1:.init(x:69+32*turn,y:136+sweep),controlPoint2:.init(x:117,y:121+phase*3))
        belly.curve(to:.init(x:245,y:145),controlPoint1:.init(x:197,y:158),controlPoint2:.init(x:218,y:164-20*turn))
        belly.line(to:.init(x:250,y:219))
        belly.line(to:.init(x:10,y:219))
        belly.close()
        ivory.setFill()
        belly.fill()
        ctx.restoreGState()
        flipper(111-14*turn,153,0.87+flap-0.49*effort,53+turn*5)
        let elapsed = t-blink
        let lid = still || elapsed>0.26 ? 1 : max(0.1,1-pow(sin(elapsed * .pi / 0.26),2))
        let tracking = (NSEvent.mouseLocation.x - (window?.frame.midX ?? 0))/80
        let dart = tanh(4*sin(stroke*0.77))*effort*5
        let dx = still ? 0 : min(5,max(-5,tracking)) + gaze*0.4 + dart
        for side in [-1.0,1.0] {
            let x = 203.25-46*turn+side*(15.75+9*turn)+dx
            ctx.saveGState()
            ctx.translateBy(x:x,y:110+gaze)
            ctx.rotate(by:-side*effort*0.44)
            NSColor.white.setFill()
            if done>0.5 {
                let smile = NSBezierPath()
                smile.move(to:.init(x:-9,y:4))
                smile.curve(to:.init(x:9,y:4),controlPoint1:.init(x:-6,y:-11),controlPoint2:.init(x:6,y:-11))
                smile.lineWidth = 7
                smile.lineCapStyle = .round
                NSColor.white.setStroke()
                smile.stroke()
            } else {
                let height = (29-21*blocked+waiting*7-effort*10+focus*side*6)*lid
                NSBezierPath(roundedRect:NSRect(x:-6.8,y:-height/2,width:13.6,height:height),xRadius:7,yRadius:7).fill()
            }
            ctx.restoreGState()
        }
        ctx.restoreGState()
    }
}
let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let panel = NSPanel(contentRect:NSRect(x:0,y:0,width:126,height:118),styleMask:[.borderless,.nonactivatingPanel],backing:.buffered,defer:false)
panel.isOpaque = false
panel.backgroundColor = .clear
panel.level = .floating
panel.hidesOnDeactivate = false
panel.collectionBehavior = [.canJoinAllSpaces,.fullScreenAuxiliary]
panel.hasShadow = false
panel.title = "Zivora Mini"
let whale = Whale(frame:panel.contentView!.bounds)
panel.contentView = whale
if !panel.setFrameUsingName("ZivoraMini") || !NSScreen.screens.contains(where:{$0.visibleFrame.contains(panel.frame)}) {
    let area = NSScreen.main!.visibleFrame
    panel.setFrameOrigin(NSPoint(x:area.maxX-148,y:area.minY+28))
}
panel.orderFrontRegardless()
whale.activity.refresh()
Timer.scheduledTimer(withTimeInterval:0.45,repeats:true) { _ in whale.activity.refresh() }
Timer.scheduledTimer(withTimeInterval:1/60.0,repeats:true) { _ in whale.tick() }
app.run()
