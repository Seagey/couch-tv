' Link this TV to your account, on a Roku: the pure part (7 Dec 2026). Nothing here makes a node, reads a file or
' asks the network, so the tests run every function in an off-Roku BrightScript interpreter (tests/test_roku_account.py).
' It leans on DesignLib.brs for the type checks (dlIsStr and friends), so the two are always loaded together.
'
' The flow is Couch TV Studio's device sign in, the same one Couch TV Setup and the Samsung and LG home use
' (tv-home/web/account-link.js, tools/tv-designer/server/cloud/setup.mjs):
'   POST /v1/setup/device          -> a short code, and the page to press Allow on
'   POST /v1/setup/device/poll     every few seconds until Allow
'   POST /v1/setup/tv              this TV, named and described: its link, its design code, its home
'   POST /v1/setup/done            the TV took the link; /v1/setup/end then lets the 2 hour sign in go
' and then, with the link: GET /v1/setup/inbox (sends made for this TV) and POST /v1/setup/leave (Unlink).
' A Roku channel's own web request sends no Origin header, which Studio treats as a program (as Setup is), not a web page.
'
' Every answer is untrusted: each reader below checks it and returns a plain answer or a kind of failure.
' AccountLink.brs does the nodes, the registry and the requests.

function alStudio() as String
    return "https://couchtv.joshuaseage.com"
end function

function alMatch(v as Dynamic, pattern as String) as Boolean
    if not dlIsStr(v) then return false
    return CreateObject("roRegex", pattern, "").isMatch(v)
end function

' the link and the device code: a long random word (a password, never shown or logged)
function alLinkOk(v as Dynamic) as Boolean
    return alMatch(v, "^[A-Za-z0-9_-]{32,128}$")
end function

function alUuidOk(v as Dynamic) as Boolean
    return alMatch(v, "^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
end function

' the code the TV shows: 8 letters and numbers without the look-alikes, as ABCD-EFGH
function alUserCodeOk(v as Dynamic) as Boolean
    return alMatch(v, "^[23456789ABCDEFGHJKMNPQRSTVWXYZ]{4}-[23456789ABCDEFGHJKMNPQRSTVWXYZ]{4}$")
end function

' a design code from the account's inbox or the link: CTV1- and 43 characters
function alCodeOk(v as Dynamic) as Boolean
    return alMatch(v, "^CTV1-[A-Za-z0-9_-]{43}$")
end function

' words for the account: no control characters or angle brackets, spaces squashed, cut to n
function alClean(v as Dynamic, n as Integer) as String
    if not dlIsStr(v) then return ""
    s = CreateObject("roRegex", "[\x00-\x1f\x7f<>]", "").replaceAll(Left(v, n * 4), " ")
    s = CreateObject("roRegex", "\s+", "").replaceAll(s, " ").trim()
    return Left(s, n)
end function

' percent encoding for a name in an address (letters, numbers and - _ . ~ stay; anything else is a % pair, non ASCII is a space)
function alEnc(v as String) as String
    hex = "0123456789ABCDEF"
    out = ""
    for i = 1 to Len(v)
        c = Asc(Mid(v, i, 1))
        if c > 126 or c < 32 then c = 32
        ch = Chr(c)
        if CreateObject("roRegex", "^[A-Za-z0-9._~-]$", "").isMatch(ch)
            out = out + ch
        else
            out = out + "%" + Mid(hex, Int(c / 16) + 1, 1) + Mid(hex, (c mod 16) + 1, 1)
        end if
    end for
    return out
end function

' ---------- what this Roku says about itself ----------
' facts: { brand, model, w, h } as roDeviceInfo gave them (any may be missing). The profile Studio checks (setupProfile):
' platform "Roku OS" is how My TVs knows it is a Roku.
function alProfile(facts as Object) as Object
    p = { platform: "Roku OS" }
    brand = alClean(facts.brand, 40)
    if brand = "" then brand = "Roku"
    p.brand = brand
    model = alClean(facts.model, 40)
    if model <> "" then p.model = model
    w = dlNum(facts.w, 0, 9999, true)
    h = dlNum(facts.h, 0, 9999, true)
    if w <> invalid and h <> invalid and w >= 100 and h >= 100 then p.res = w.toStr() + "x" + h.toStr()
    return p
end function

' the name this TV has in the account: the one it had before, else its maker ("TCL TV"), else "Roku TV"
function alName(profile as Object, kept as Dynamic) as String
    n = alClean(kept, 40)
    if n <> "" then return n
    b = alClean(profile.brand, 30)
    if b <> "" and LCase(b) <> "roku" then return Left(b + " TV", 40)
    return "Roku TV"
end function

' ---------- the steps ----------
' answer to /v1/setup/device: { ok: true, device, code, verify, page, every (seconds), secs } or { ok: false, kind }
' kind: "offline" (no answer), "slow" (429), "busy"
function alReadStart(status as Integer, body as Dynamic, name as String) as Object
    if status = 429 then return { ok: false, kind: "slow" }
    b = invalid
    if status = 201 and dlIsStr(body) and Len(body) <= 4096 then b = ParseJson(body)
    if status <> 201 or not dlIsAA(b) or not alLinkOk(b.device_code) or not alUserCodeOk(b.user_code)
        if status <= 0 then return { ok: false, kind: "offline" }
        return { ok: false, kind: "busy" }
    end if
    verify = alStudio() + "/link-setup"
    if alMatch(b.verify, "^https://[A-Za-z0-9.-]+(:[0-9]{1,5})?/link-setup$") then verify = b.verify
    secs = dlNum(b.expires_in, 60, 900, true)
    if secs = invalid then secs = 600
    every = dlNum(b.interval, 3, 30, true)
    if every = invalid then every = 5
    code = b.user_code
    short = Left(code, 4) + Right(code, 4)
    return { ok: true, device: b.device_code, code: code, verify: verify, name: name, every: every, secs: secs,
        page: verify + "?c=" + short + "&n=" + alEnc(name) + "&t=1" }
end function

' answer to /v1/setup/device/poll: { state: "waiting" | "denied" | "offline" | "token", token }
function alReadPoll(status as Integer, body as Dynamic) as Object
    if status = 428 or status = 429 then return { state: "waiting" }
    if status = 401 then return { state: "denied" }
    if status = 200 and dlIsStr(body) and Len(body) <= 4096
        b = ParseJson(body)
        if dlIsAA(b) and alLinkOk(b.token) then return { state: "token", token: b.token }
    end if
    if status <= 0 then return { state: "offline" }
    return { state: "waiting" }
end function

' what is sent to /v1/setup/tv: this TV, its name, and the row it had in the account before (tvId, "" for none)
function alTvBody(profile as Object, name as String, tvId as String) as String
    b = { tv: profile, name: name, tv_page: true }
    if alUuidOk(tvId) then b.tv_id = tvId
    return FormatJson(b)
end function

' answer to /v1/setup/tv: { state: "linked", link, tvId, name, design, code, home } or { state: "full" | "gone" | "offline" | "failed" }
' "gone": the row this TV had was removed from the account, so it should ask again as a new TV
function alReadTv(status as Integer, body as Dynamic) as Object
    if status = 409 then return { state: "full" }
    if status = 404 then return { state: "gone" }
    b = invalid
    if status = 200 and dlIsStr(body) and Len(body) <= 4000000 then b = ParseJson(body)
    if not dlIsAA(b) or not alLinkOk(b.link) or not alUuidOk(b.tv_id)
        if status <= 0 then return { state: "offline" }
        return { state: "failed" }
    end if
    code = ""
    if alCodeOk(b.code) then code = b.code
    return { state: "linked", link: b.link, tvId: b.tv_id, name: alClean(b.name, 40), design: alClean(b.design, 60), code: code,
        home: alReadHome(b.home) }
end function

' what is sent to /v1/setup/done
function alDoneBody(tvId as String, link as String, ok as Boolean, profile as Object) as String
    return FormatJson({ tv_id: tvId, ok: ok, linked: ok, link: link, tv: profile })
end function

' ---------- the inbox ----------
' answer to GET /v1/setup/inbox: { state: "item", code, title, poll } | { state: "none", poll } | { state: "unlinked" } |
' { state: "wait", wait (seconds) } | { state: "error" }. A 401 means Studio no longer knows this link.
function alReadInbox(status as Integer, body as Dynamic, retry as Integer) as Object
    if status = 401 then return { state: "unlinked" }
    if status = 429
        w = retry
        if w < 30 then w = 30
        if w > 86400 then w = 86400
        return { state: "wait", wait: w }
    end if
    j = invalid
    if status = 200 and dlIsStr(body) and Len(body) <= 65536 then j = ParseJson(body)
    if not dlIsAA(j) or not dlIsList(j.items) then return { state: "error" }
    poll = dlNum(j.poll, 30, 1728000, true)
    if poll = invalid then poll = 604800
    out = { state: "none", poll: poll }
    items = j.items
    last = items.count() - 1
    first = last - 4
    if first < 0 then first = 0
    for i = last to first step -1
        it = items[i]
        if dlIsAA(it) and alCodeOk(it.code)
            return { state: "item", code: it.code, title: alClean(it.title, 60), poll: poll }
        end if
    end for
    return out
end function

' ---------- your home ----------
' The pack that rides with the link or with a design code (HOME-DETAILS-PAYLOAD.md), read into a small checked copy or dropped:
' { people: [{ id, name, kids }], town: { name, lat, lon }, wifi: { name, password } | invalid, rooms: [labels], rev }, or
' { wipe: true } when the account cleared it. This home draws the people switch; the rest is kept for what a Roku can show.
function alReadHome(h as Dynamic) as Dynamic
    if not dlIsAA(h) then return invalid
    v = dlNum(h.v, 1, 99, true)
    rev = dlNum(h.rev, 0, 2000000000, true)
    if v = invalid or rev = invalid then return invalid
    if v = 1 and dlTrue(h.wipe) then return { wipe: true, rev: rev }
    out = { people: [], rev: rev }
    seen = {}
    for each p in dlList(h.people)
        if out.people.count() >= 8 then exit for
        if dlIsAA(p) and alMatch(p.id, "^p_[a-z0-9]{6,12}$")
            name = alClean(p.name, 24)
            if name <> "" and not seen.doesExist(p.id)
                seen[p.id] = true
                out.people.push({ id: p.id, name: name, kids: dlTrue(p.kids) })
            end if
        end if
    end for
    t = h.town
    if dlIsAA(t)
        tn = alClean(t.name, 40)
        lat = dlNum(t.lat, -90, 90)
        lon = dlNum(t.lon, -180, 180)
        if tn <> "" and dlIsNum(t.lat) and dlIsNum(t.lon) and t.lat >= -90 and t.lat <= 90 and t.lon >= -180 and t.lon <= 180 then out.town = { name: tn, lat: Int(lat * 100 + 0.5) / 100.0, lon: Int(lon * 100 + 0.5) / 100.0 }
    end if
    if v = 1 and dlIsAA(h.wifi)
        ssid = h.wifi.name
        pw = h.wifi.password
        if dlIsStr(ssid) and dlIsStr(pw) and Len(ssid.trim()) > 0 and Len(ssid) <= 32 and Len(pw) <= 63
            if not alMatch(ssid, "[\x00-\x1f\x7f]") and not alMatch(pw, "[\x00-\x1f\x7f]") then out.wifi = { name: ssid, password: pw }
        end if
    end if
    rooms = []
    d = h.details
    if dlIsAA(d) and dlIsAA(d.rooms)
        for each k in d.rooms.keys()
            r = d.rooms[k]
            if rooms.count() < 10 and alUuidOk(k) and dlIsAA(r)
                label = alClean(r.label, 30)
                if label <> "" then rooms.push(label)
            end if
        end for
    end if
    out.rooms = rooms
    return out
end function
