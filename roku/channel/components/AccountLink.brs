' Link this TV to your account, on a Roku (7 Dec 2026). Part of HomeScene (same m). The pure part, the readers of every
' answer, is AccountLib.brs; this file is the screen, the registry and the requests.
'
' Settings (the * key, or OK on Settings at the end of the apps) has Link this TV to your account. The TV shows a short code
' big, with the page to open on a phone. The person signs in to Couch TV Studio there, checks the code matches and presses
' Yes, link it. While that screen is open, and only then, the TV asks every few seconds whether that happened. A Roku
' channel cannot draw a QR code, so the page is shown as words (couchtv.joshuaseage.com/link-setup) next to the code.
'
' The link is a password for this TV. It is kept in this channel's own registry section (private to the channel), sent
' only to Couch TV Studio over https in an Authorization header, and never printed, shown, put in an address, in a
' design or given to the bridge. The setup token (2 hours, this sign in only) lives in memory and is let go at the end.
'
' Once linked: the home details that ride with the link (people, town, Wi-Fi, room names) are kept, the people show on the
' switch when there is no bridge, and a design waiting in the account's inbox is asked for. The design on this TV is never
' replaced without a yes. Unlink tells Studio and forgets the link and the home details here.

sub acctInit()
    m.acct = CreateObject("roRegistrySection", "couchtv-account")
    m.al = invalid
    m.alHeld = invalid
    m.alRes = invalid
    m.alWhy = ""
    m.alAsked = ""
    m.alCodeWhy = ""
    m.alBusy = false
    m.top.findNode("alTick").observeField("fire", "acctOnTick")
    acctLoadHome()
end sub

' ---------- what is kept ----------
function acctLink() as String
    v = m.acct.read("link")
    if alLinkOk(v) then return v
    return ""
end function

function acctLinked() as Boolean
    return acctLink() <> ""
end function

' the people the account gave, when no bridge gives them
sub acctLoadHome()
    if hasBridge() then return
    home = invalid
    if m.acct.exists("home") then home = ParseJson(m.acct.read("home"))
    if dlIsAA(home) and dlIsList(home.people) and home.people.count() > 0
        list = []
        found = false
        for each p in home.people
            list.push({ id: p.id, name: p.name })
            if p.id = m.who then found = true
        end for
        m.people = list
        if not found
            m.who = list[0].id
            m.shownWho = m.who
        end if
    end if
end sub

sub acctTakeHome(h as Object)
    if dlTrue(h.wipe)
        m.acct.delete("home")
        m.acct.flush()
        if not hasBridge() then m.people = []
        drawTop()
        designData()
        return
    end if
    old = invalid
    if m.acct.exists("home") then old = ParseJson(m.acct.read("home"))
    if dlIsAA(old) and dlIsNum(old.rev) and old.rev > h.rev then return
    text = FormatJson(h)
    if Len(text) > 6000
        h.rooms = []
        h.delete("wifi")
        text = FormatJson(h)
    end if
    m.acct.write("home", text)
    m.acct.flush()
    acctLoadHome()
    drawTop()
    designData()
end sub

' ---------- the device facts ----------
function acctDeviceFacts() as Object
    f = { brand: "", model: "", w: 0, h: 0 }
    di = CreateObject("roDeviceInfo")
    if di = invalid then return f
    if FindMemberFunction(di, "GetModelDetails") <> invalid
        md = di.GetModelDetails()
        if dlIsAA(md) and dlIsStr(md.VendorName) then f.brand = md.VendorName
    end if
    if FindMemberFunction(di, "GetModelDisplayName") <> invalid then f.model = di.GetModelDisplayName()
    if f.model = "" and FindMemberFunction(di, "GetModel") <> invalid then f.model = di.GetModel()
    if FindMemberFunction(di, "GetDisplaySize") <> invalid
        sz = di.GetDisplaySize()
        if dlIsAA(sz) then
            f.w = sz.w
            f.h = sz.h
        end if
    end if
    return f
end function

function acctStore() as String
    cfg = {}
    if m.bridgeCfg <> invalid then cfg = m.bridgeCfg
    return dlStoreFor(cfg)
end function

' ---------- the link screen ----------
sub acctOpen()
    clock = CreateObject("roTimespan")
    m.al = { state: "opening", misses: 0, clock: clock, usedId: false, fail: false, token: "", s: invalid, msg: "", name: "" }
    m.top.findNode("alTick").control = "stop"
    acctDraw()
    profile = alProfile(acctDeviceFacts())
    m.al.profile = profile
    m.al.name = alName(profile, m.acct.read("tvname"))
    fetch("al-start", alStudio() + "/v1/setup/device", "POST", "{}", 15000)
end sub

sub acctClose()
    m.top.findNode("alTick").control = "stop"
    m.al = invalid
    g = m.top.findNode("alink")
    clearGroup(g)
    g.visible = false
    say("")
end sub

sub acctArm(secs as Integer)
    t = m.top.findNode("alTick")
    t.control = "stop"
    t.duration = secs
    t.control = "start"
end sub

function acctKey(key as String) as Boolean
    if key = "back"
        if m.al.state <> "linking" then acctClose()
    else if key = "OK"
        if m.al.state = "done"
            acctClose()
        else if m.al.state <> "linking" and m.al.state <> "opening"
            acctOpen()
        end if
    end if
    return true
end function

sub acctOnTick()
    if m.al = invalid or m.al.state <> "waiting" then return
    if m.al.clock.TotalSeconds() > m.al.s.secs
        m.al.state = "gone"
        acctDraw()
        return
    end if
    fetch("al-poll", alStudio() + "/v1/setup/device/poll", "POST", FormatJson({ device_code: m.al.s.device }), 15000)
end sub

function acctProblem(kind as String) as String
    if kind = "slow" then return "Too many tries. Wait a few minutes, then try again."
    if kind = "offline" then return "Could not reach Couch TV Studio. Check the TV is online, then try again."
    if kind = "full" then return "Your account already has the most TVs it can keep. Remove one on the website, then try again."
    if kind = "busy" then return "Couch TV Studio is busy. Try again in a few minutes."
    return "That did not work. Try again."
end function

sub acctLine(g as Object, text as String, fontName as String, size as Integer, color as String, y as Integer)
    l = makeLabel(text, fontName, size, color)
    l.translation = [160, y]
    l.width = 1600
    l.horizAlign = "center"
    g.appendChild(l)
end sub

sub acctDraw()
    g = m.top.findNode("alink")
    clearGroup(g)
    g.visible = true
    bg = CreateObject("roSGNode", "Rectangle")
    bg.width = 1920
    bg.height = 1080
    bg.color = "0x0B0D12F7"
    g.appendChild(bg)
    soft = "0xFFFFFFB8"
    white = "0xFFFFFFFF"
    s = m.al.state
    acctLine(g, "Link this TV to your account", "Inter-Medium", 44, white, 120)
    if s = "waiting"
        acctLine(g, "On your phone, open", "Inter-Regular", 36, soft, 250)
        acctLine(g, Mid(m.al.s.verify, 9), "Inter-Medium", 56, white, 310)
        acctLine(g, "and type this code", "Inter-Regular", 36, soft, 420)
        acctLine(g, m.al.s.code, "Antonio-Light", 260, white, 480)
        acctLine(g, "Sign in, check the code matches, then press Yes, link it.", "Inter-Regular", 34, soft, 840)
        acctLine(g, "It works for 10 minutes. Press Back to stop.", "Inter-Regular", 30, soft, 910)
    else if s = "opening"
        acctLine(g, "Making a code...", "Inter-Regular", 40, soft, 480)
    else if s = "linking"
        acctLine(g, "Linking this TV...", "Inter-Regular", 40, soft, 480)
    else if s = "done"
        acctLine(g, "Linked", "Inter-Medium", 72, white, 400)
        n = ""
        if m.al.name <> "" then n = " as " + m.al.name
        acctLine(g, "This TV is linked to your Couch TV Studio account" + n + ".", "Inter-Regular", 34, soft, 540)
        acctLine(g, "Designs you send to it come straight here. The design on it now stays.", "Inter-Regular", 34, soft, 600)
        acctLine(g, "Press OK.", "Inter-Medium", 36, white, 760)
    else
        msg = "That code ran out, or No was pressed."
        if s = "error" then msg = m.al.msg
        acctLine(g, msg, "Inter-Regular", 36, soft, 440)
        acctLine(g, "Press OK to try again. Press Back to close.", "Inter-Medium", 34, white, 700)
    end if
end sub

sub acctFail(kind as String)
    if m.al = invalid then return
    m.al.state = "error"
    m.al.msg = acctProblem(kind)
    m.al.token = ""
    acctDraw()
end sub

' ---------- answers ----------
sub acctFetched(tag as String, status as Integer, body as String, retry as Integer)
    if tag = "al-start"
        if m.al = invalid or m.al.state <> "opening" then return
        r = alReadStart(status, body, m.al.name)
        if not r.ok
            acctFail(r.kind)
            return
        end if
        m.al.state = "waiting"
        m.al.s = r
        m.al.clock.Mark()
        acctDraw()
        acctArm(r.every)
    else if tag = "al-poll"
        if m.al = invalid or m.al.state <> "waiting" then return
        r = alReadPoll(status, body)
        if r.state = "waiting"
            m.al.misses = 0
            acctArm(m.al.s.every)
        else if r.state = "offline"
            m.al.misses = m.al.misses + 1
            if m.al.misses < 5 then acctArm(m.al.s.every) else acctFail("offline")
        else if r.state = "denied"
            m.al.state = "gone"
            acctDraw()
        else
            m.al.state = "linking"
            m.al.token = r.token
            m.al.s.device = ""
            acctDraw()
            acctRegister(true)
        end if
    else if tag = "al-tv"
        if m.al = invalid or m.al.state <> "linking" then return
        r = alReadTv(status, body)
        if r.state = "gone" and m.al.usedId
            m.acct.delete("tvid")
            acctRegister(false)
        else if r.state = "linked"
            acctTake(r)
        else
            acctFail(r.state)
        end if
    else if tag = "al-done"
        if m.al = invalid then return
        t = m.al.token
        m.al.token = ""
        if t <> "" then fetch("al-end", alStudio() + "/v1/setup/end", "POST", "{}", 15000, t)
        if m.al.fail then return
        acctLinkedHere(m.alRes)
    else if tag = "al-inbox"
        acctInboxAnswer(alReadInbox(status, body, retry))
    else if tag = "al-code"
        acctCodeAnswer(status, body)
    end if
end sub

' the setup token registers this TV (as the row it had before, when it had one)
sub acctRegister(useId as Boolean)
    tvId = ""
    if useId then tvId = m.acct.read("tvid")
    m.al.usedId = alUuidOk(tvId)
    fetch("al-tv", alStudio() + "/v1/setup/tv", "POST", alTvBody(m.al.profile, m.al.name, tvId), 20000, m.al.token)
end sub

' Studio gave this TV its link: keep it, check it was kept, tell Studio the TV took it
sub acctTake(r as Object)
    had = acctLink()
    m.acct.write("link", r.link)
    m.acct.flush()
    if m.acct.read("link") <> r.link
        m.al.fail = true
        fetch("al-done", alStudio() + "/v1/setup/done", "POST", alDoneBody(r.tvId, r.link, false, m.al.profile), 15000, m.al.token)
        acctFail("failed")
        return
    end if
    m.acct.write("tvid", r.tvId)
    m.acct.write("tvname", r.name)
    m.acct.flush()
    if had <> "" and had <> r.link then fetch("al-leave", alStudio() + "/v1/setup/leave", "POST", "{}", 15000, had)
    m.alRes = r
    fetch("al-done", alStudio() + "/v1/setup/done", "POST", alDoneBody(r.tvId, r.link, true, m.al.profile), 15000, m.al.token)
end sub

sub acctLinkedHere(r as Object)
    m.al.state = "done"
    m.al.name = r.name
    acctDraw()
    m.acct.delete("inbox_at")
    if r.code <> "" and acctStore() <> ""
        acctGetCode(r.code, "link")
    else
        if r.home <> invalid then acctTakeHome(r.home)
        acctInbox("link")
    end if
end sub

' ---------- the account's inbox and design codes ----------
sub acctInbox(why as String)
    link = acctLink()
    if link = "" or m.alBusy then return
    if why = "auto"
        if m.top.dialog <> invalid or m.al <> invalid then return
        last = Val(m.acct.read("inbox_at"))
        if last > 0 and CreateObject("roDateTime").AsSeconds() - last < 1800 then return
    end if
    m.acct.write("inbox_at", CreateObject("roDateTime").AsSeconds().toStr())
    m.acct.flush()
    m.alWhy = why
    m.alAsked = link
    m.alBusy = true
    fetch("al-inbox", alStudio() + "/v1/setup/inbox", "GET", "", 15000, link)
end sub

sub acctInboxAnswer(a as Object)
    m.alBusy = false
    if a.state = "item"
        acctGetCode(a.code, "inbox")
    else if a.state = "unlinked"
        ' Studio no longer knows this link: forget it (a newer one written meanwhile stays)
        if acctLink() = m.alAsked then acctForget()
        if m.alWhy = "manual" then say("This TV is no longer linked to your account.", true)
    else if m.alWhy = "manual"
        if a.state = "none" then say("Nothing new from your account.") else say("Could not reach Couch TV Studio. Try again.", true)
    end if
end sub

sub acctGetCode(code as String, why as String)
    base = acctStore()
    if base = "" then return
    m.alCodeWhy = why
    fetch("al-code", base + "/v1/designs/fetch", "POST", FormatJson({ code: code }), 15000)
end sub

' the store's answer to a code: its home details are kept, its design is offered
sub acctCodeAnswer(status as Integer, body as String)
    why = m.alCodeWhy
    took = false
    d = invalid
    if status = 200 and Len(body) <= 4000000
        j = ParseJson(body)
        if dlIsAA(j)
            home = alReadHome(j.home)
            if home <> invalid
                acctTakeHome(home)
                took = true
            end if
        end if
        d = dlAccept(body)
    else if why <> "link"
        say(dlFetchProblem(status), true)
    end if
    ' the home that came with the link itself, when its code did not bring one
    if why = "link" and not took and m.alRes <> invalid and m.alRes.home <> invalid then acctTakeHome(m.alRes.home)
    if d <> invalid then acctOffer(d, why)
    if why = "link" then acctInbox("link")
end sub

' A design from the account. With none on this TV it is kept and asked about, as a design got by code is. With one
' already (the plain home chosen counts), a design that only came along with the link is left out, and a design that was
' sent is held, and replaces the one here only on a yes.
sub acctOffer(d as Object, why as String)
    if not designAvailable()
        if designKeep(d) then designAsk() else say("This TV has no room to keep that design.", true)
        return
    end if
    if why = "link" then return
    m.alHeld = d
    dlg = CreateObject("roSGNode", "StandardMessageDialog")
    if dlg = invalid then return
    dlg.title = "Use this design?"
    dlg.message = ["A design from your account is ready. It replaces the design on this TV."]
    dlg.buttons = ["Use it", "Keep mine"]
    dlg.observeField("buttonSelected", "acctOnReplace")
    m.top.dialog = dlg
end sub

sub acctOnReplace()
    dlg = m.top.dialog
    if dlg = invalid then return
    yes = dlg.buttonSelected = 0
    dlg.close = true
    d = m.alHeld
    m.alHeld = invalid
    if yes and d <> invalid
        if designKeep(d)
            m.reg.write("ok", "1")
            m.reg.delete("off")
            m.reg.flush()
            designRefresh()
        else
            say("This TV has no room to keep that design.", true)
        end if
    end if
end sub

' ---------- Unlink ----------
sub acctAskUnlink()
    dlg = CreateObject("roSGNode", "StandardMessageDialog")
    if dlg = invalid then return
    dlg.title = "Unlink this TV?"
    dlg.message = ["Designs you send from Couch TV Studio stop coming here, and your people and town go from this TV. The design on it stays."]
    dlg.buttons = ["Unlink", "Keep it linked"]
    dlg.observeField("buttonSelected", "acctOnUnlink")
    m.top.dialog = dlg
end sub

sub acctOnUnlink()
    dlg = m.top.dialog
    if dlg = invalid then return
    yes = dlg.buttonSelected = 0
    dlg.close = true
    if yes then acctUnlink()
end sub

' the link is gone here whatever Studio answers; Studio is told so its inbox is emptied
sub acctUnlink()
    had = acctLink()
    acctForget()
    if had <> "" then fetch("al-leave", alStudio() + "/v1/setup/leave", "POST", "{}", 15000, had)
    say("This TV is no longer linked to your account.")
end sub

sub acctForget()
    m.acct.delete("link")
    m.acct.delete("home")
    m.acct.delete("inbox_at")
    m.acct.flush()
    if not hasBridge()
        m.people = []
        m.who = ""
        m.shownWho = ""
    end if
    drawTop()
    designData()
end sub
