"""Optional end-to-end test: starts the real server and site, then drives a phone host, a desktop guest and a
table screen through lobby, play, refresh-rejoin and results. Needs: pip install aiohttp playwright (+ a Chromium).
   Run: KYN_CHROME=/path/to/chrome KYN_SITE_DIR=/path/to/site python3 server/tests/e2e_browser.py"""
import subprocess, sys, time, os, json, re, tempfile
from playwright.sync_api import sync_playwright

PY = sys.executable                      # needs aiohttp and playwright installed
SH = os.environ.get("KYN_SHOTS", "/tmp/kyn-shots")
os.makedirs(SH, exist_ok=True)
CHROME = os.environ.get("KYN_CHROME")    # optional path to a Chromium binary
SITE = os.environ.get("KYN_SITE_DIR")   # the folder that contains the kyn/ pages
if not SITE:
    sys.exit("Set KYN_SITE_DIR to the site folder that contains kyn/")
env = dict(os.environ, KYN_DEV="1", KYN_PORT="8791", KYN_DATA_DIR=tempfile.mkdtemp(prefix="kyn-e2e-"))
srv = subprocess.Popen([PY, "server.py"], cwd=os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."), env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
web = subprocess.Popen([sys.executable, "-m", "http.server", "8788", "--bind", "127.0.0.1", "--directory", SITE],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(1.5)
URL = "http://localhost:8788/kyn/"
problems = []
def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond: problems.append(msg)

def step(page):
    if page.locator("#g-suitpick").is_visible():
        try:
            page.locator("#g-suitbtns button").first.click(timeout=2000)
        except Exception:
            return False                      # the panel closed between looking and clicking
        return True
    try:
        legal = page.locator("#g-hand button.legal")
        if legal.count():
            legal.first.click(timeout=2000); return True
        if page.locator("#g-draw").is_visible() and page.locator("#g-draw").is_enabled():
            page.locator("#g-draw").click(timeout=2000); return True
    except Exception:
        pass                                  # the screen changed between looking and clicking; try again next time
    return False

try:
  with sync_playwright() as p:
    b = p.chromium.launch(executable_path=CHROME,
                          args=["--no-sandbox"])
    errors = []
    def ctx(w, h, mobile=False):
        c = b.new_context(viewport={"width": w, "height": h}, is_mobile=mobile, has_touch=mobile)
        pg = c.new_page()
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.on("dialog", lambda d: (errors.append("DIALOG: " + d.message), d.dismiss()))
        return c, pg
    cA, A = ctx(390, 844, True)
    A.goto(URL)
    A.fill("#host-name", "Ann"); A.select_option("#host-cpus", "0"); A.select_option("#host-decks", "2")
    check(A.input_value("#host-losing") == "300", "losing score defaults to 300 on the host form")
    A.fill("#host-losing", "60")
    A.click("#host-form button[type=submit]")
    A.wait_for_selector("#screen-lobby:not([hidden])")
    code = A.inner_text("#lobby-code").strip()
    check(bool(re.fullmatch(r"[A-Z]{4}", code)), f"host sees a 4-letter code ({code})")
    check(A.input_value("#lobby-losing") == "60" and "60 points" in A.inner_text("#lobby-settings"), "host's losing score (60) shows in the lobby")
    check(A.locator("#start-btn").is_disabled(), "start disabled with 1 human + 0 CPUs")
    check("Need at least" in A.inner_text("#start-why"), "host told why start is disabled")
    A.screenshot(path=f"{SH}/1-lobby-phone.png")

    cB, B = ctx(1280, 800)
    B.goto(URL + "?code=" + code.lower())
    check(B.input_value("#join-code") == code, "invite link prefills the join code")
    B.fill("#join-name", "<img src=x onerror=alert(1)>Bo")
    B.click("#join-form button[type=submit]")
    B.wait_for_selector("#screen-lobby:not([hidden])")
    A.wait_for_function("document.querySelectorAll('#lobby-players li').length === 2")
    names = A.locator("#lobby-players li .fw-semibold").all_inner_texts()
    check(len(names) == 2 and "<img" in names[1], f"hostile name shown as text: {names}")
    check(A.locator("#lobby-players img").count() == 0, "no injected elements from the name")
    check(A.locator("#start-btn").is_enabled(), "start enabled with 2 humans, 0 CPUs")
    check(B.locator("#start-btn").is_hidden() and B.locator("#lobby-host-controls").is_hidden(), "guest sees no host controls")
    check("60 points" in B.inner_text("#lobby-settings"), "guest sees the losing score too")
    check(A.input_value("#lobby-decks") == "2" and "Decks: 2" in B.inner_text("#lobby-settings"), "host chose 2 decks; guest sees it")
    A.fill("#lobby-losing", "80"); A.press("#lobby-losing", "Tab")
    B.wait_for_function("document.getElementById('lobby-settings').textContent.includes('80 points')", timeout=5000)
    check(True, "changing the losing score in the lobby reaches the guest")

    cC, C = ctx(1600, 900)
    C.goto(URL)
    C.locator("summary", has_text="Show the game on a TV").click()
    C.fill("#watch-code", code)
    C.click("#watch-form button[type=submit]")
    C.wait_for_selector("#screen-lobby:not([hidden])")
    check(C.locator("#start-btn").is_hidden(), "table screen has no controls")

    A.click("#start-btn")
    for pg in (A, B, C):
        pg.wait_for_selector("#screen-game:not([hidden])")
    check("2 decks" in A.inner_text("#g-decks-hdr") and "2 decks" in C.inner_text("#g-decks-hdr"), "game header and table screen show the deck count")
    check("80" in A.inner_text("#g-losing") and "80" in C.inner_text("#g-losing"), "game header and table screen show the chosen losing score")
    check(A.locator("#g-hand button").count() >= 7 and B.locator("#g-hand button").count() >= 7, "each phone shows its own hand (7+ cards; a forced draw can add more)")
    check(C.locator("#g-handwrap").is_hidden() and C.locator("#g-hand button").count() == 0, "table screen shows no hand")
    # the knock rule: both buttons are on screen all the time, whether or not anything is owed
    check(A.locator("#g-knock").is_visible() and A.locator("#g-knock").is_enabled(), "Knock button is always present next to Draw")
    check(A.locator("#g-seats button:has-text('Did not knock')").count() >= 1, "every other player has a 'Did not knock' button")
    check(C.locator("#g-seats button:has-text('Did not knock')").count() == 0 and C.locator("#g-knock").is_hidden(), "table screen has neither button")
    A.click("#g-knock")
    A.wait_for_function("document.querySelector('#g-log').innerText.includes('knocks on the table')", timeout=5000)
    check(True, "knocking shows in the log for everyone")
    A.locator("#g-seats button:has-text('Did not knock')").first.click()
    A.wait_for_function("document.querySelector('#g-log').innerText.includes('nothing to call out')", timeout=5000)
    check(A.locator("#toast").is_hidden(), "a call-out with nothing to call out is a quiet no-op, not an error")
    # play a few moves, then screenshot each view
    for _ in range(4):
        step(A); step(B); time.sleep(0.15)
    A.screenshot(path=f"{SH}/2-game-phone.png"); B.screenshot(path=f"{SH}/3-game-desktop.png"); C.screenshot(path=f"{SH}/4-table.png")

    # refresh the host mid-game: they land back in the game with their hand
    A.reload()
    A.wait_for_selector("#screen-game:not([hidden])", timeout=8000)
    check(A.locator("#g-hand button").count() >= 1, "refresh rejoins the game with a hand")

    # play it out
    deadline = time.time() + 90
    while time.time() < deadline:
        if A.locator("#g-results").is_visible() and B.locator("#g-results").is_visible(): break
        step(A); step(B); time.sleep(0.05)
    check(A.locator("#g-results").is_visible(), "round ends and results show")
    check(A.locator("#g-next").is_visible() or A.locator("#g-rematch").is_visible(), "host gets the next-round / rematch button")
    check(B.locator("#g-next").is_hidden() and B.locator("#g-rematch").is_hidden(), "guest does not")
    A.screenshot(path=f"{SH}/5-results-phone.png"); C.screenshot(path=f"{SH}/6-table-results.png")
    check(C.locator("#g-results").is_visible(), "table screen shows results too")
    if A.locator("#g-next").is_visible():
        A.click("#g-next")
        B.wait_for_function("document.getElementById('g-results').hidden === true", timeout=8000)
        check(B.locator("#g-hand button").count() >= 7, "next round deals fresh hands")
    check(not errors, f"no page errors or dialogs: {errors}")
    # a wrong code gives an error, not a hang
    cD, D = ctx(390, 700, True)
    D.goto(URL); D.fill("#join-code", "ZZZZ"); D.fill("#join-name", "Zed"); D.click("#join-form button[type=submit]")
    D.wait_for_selector("#toast:not([hidden])")
    check("No open game" in D.inner_text("#toast"), "bad code shows a friendly error")

    # ---------------------------------------------------------------- take your time
    def slow_ctx(w, h, mobile=False):
        c, pg = ctx(w, h, mobile)
        c.grant_permissions(["clipboard-read", "clipboard-write"])
        return c, pg
    cH, H = slow_ctx(390, 844, True)
    H.goto(URL)
    H.fill("#host-name", "Hal")
    H.check("#host-style-slow")
    check(H.locator("#host-slow-opts").is_visible(), "choosing take-your-time shows seats and turn limit")
    H.select_option("#host-seats", "2"); H.select_option("#host-cpus", "0")
    H.click("#host-form button[type=submit]")
    H.wait_for_selector("#screen-game:not([hidden])")
    check("Take your time" in H.inner_text("#g-mode-badge"), "slow game is labelled")
    check(H.locator("#g-invite-list li").count() == 1 and H.locator("#g-return").is_visible(), "host sees one invite and the come-back note")
    check(H.locator("#g-hand button").count() >= 7, "host holds a hand straight away, before anyone has joined")
    H.screenshot(path=f"{SH}/7-slow-host-phone.png")
    H.click("#g-share-copy")
    link = H.evaluate("navigator.clipboard.readText()")
    check("code=" in link and "key=" in link, "host can copy the one link for everyone")
    cG, G = slow_ctx(1100, 800)
    G.goto(link)
    G.wait_for_selector("#screen-claim:not([hidden])")
    check("This browser is already" not in G.inner_text("#screen-claim") or G.locator("#claim-warn").is_hidden(), "fresh browser gets no replace-warning")
    G.fill("#claim-name", "Aunt"); G.click("#claim-form button[type=submit]")
    G.wait_for_selector("#screen-game:not([hidden])")
    check("key=" not in G.url, "the invitation key is wiped from the address bar")
    check("Aunt" in G.inner_text("#g-seats") and G.locator("#g-invites").is_hidden(), "guest is seated and holds no invitations")
    cX, X = ctx(390, 700, True)
    X.goto(link); X.fill("#claim-name", "Thief"); X.click("#claim-form button[type=submit]")
    X.wait_for_selector("#toast:not([hidden])")
    check("invitation" in X.inner_text("#toast").lower(), "a used invitation is refused with a friendly message")
    H.wait_for_function("document.getElementById('g-invites').hidden === true", timeout=8000)
    check(True, "host's invite panel clears once the seat is taken")
    before = G.locator("#g-hand button").all_inner_texts()
    G.reload(); G.wait_for_selector("#screen-game:not([hidden])")
    check(sorted(G.locator("#g-hand button").all_inner_texts()) == sorted(before), "refreshing keeps the seat and the same hand")
    check("Aunt" in G.inner_text("#g-seats"), "after a refresh the guest is still Aunt")
    G.click("#g-return summary"); G.click("#g-copy-return")
    back = G.evaluate("navigator.clipboard.readText()")
    check("back=" in back, "a personal return link can be copied")
    cG.close()                                      # Aunt goes away; the game waits for her
    deadline = time.time() + 40
    while time.time() < deadline:
        status = H.inner_text("#g-status")
        if "waits for them" in status: break
        if H.locator("#g-results").is_visible(): break
        if not step(H): time.sleep(0.1)
    status = H.inner_text("#g-status")
    check("Aunt" in status and "waits for them" in status, f"host is told the game is waiting for Aunt ({status!r})")
    log_before = H.inner_text("#g-log")
    time.sleep(2.5)
    check(H.inner_text("#g-status") == status and H.inner_text("#g-log") == log_before, "nothing is played for the absent player")
    check(H.locator("#g-hosttools").is_visible(), "host tools appear")
    H.click("#g-hosttools summary")
    H.click("#g-hosttools-body button:has-text('CPU play')")
    H.wait_for_function("document.getElementById('g-status').textContent.indexOf('waits for them') < 0", timeout=8000)
    check(True, "host can have a CPU play the absent player's turn")
    H.screenshot(path=f"{SH}/8-slow-host-after.png")
    cR, R = slow_ctx(390, 844, True)
    R.goto(back)
    R.wait_for_selector("#screen-game:not([hidden])", timeout=15000)
    check("Aunt" in R.inner_text("#g-seats") and R.locator("#g-hand button").count() >= 1, "the personal link brings Aunt back on another device")
    check("back=" not in R.url, "the return token is wiped from the address bar")
    R.screenshot(path=f"{SH}/9-slow-return-phone.png")
    check(not errors, f"no page errors or dialogs in take-your-time: {errors}")
    b.close()
finally:
    srv.terminate(); web.terminate()
print("PROBLEMS:", problems)
sys.exit(1 if problems else 0)
