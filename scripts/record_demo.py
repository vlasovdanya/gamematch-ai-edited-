import os
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError, sync_playwright, expect

root=Path(__file__).resolve().parents[1]
out=root/"demo-recording"
out.mkdir(exist_ok=True)
with tempfile.TemporaryDirectory() as cache, sync_playwright() as pw:
    env=dict(os.environ,NO_BROWSER="1",GAMEMATCH_CACHE=cache,PORT="0",PYTHONUTF8="1")
    proc=subprocess.Popen([sys.executable,"-u","demo.py"],cwd=root,env=env,stdout=subprocess.PIPE,text=True,encoding="utf-8")
    try:
        addr=next((x.strip() for x in proc.stdout if x.startswith("http://127.0.0.1:")),None)
        assert addr
        browser=pw.chromium.launch()
        size=dict(width=1440,height=900)
        ctx=browser.new_context(viewport=size,record_video_dir=str(out),record_video_size=size,locale="ru-RU")
        # Only the app and known Steam image CDNs are allowed. The previous
        # blanket external-request block also blocked every game cover.
        image_hosts = {
            "cdn.cloudflare.steamstatic.com",
            "cdn.akamai.steamstatic.com",
            "shared.akamai.steamstatic.com",
            "steamcdn-a.akamaihd.net",
        }
        def route_request(route):
            request = route.request
            if request.url.startswith(addr + "/"):
                route.continue_()
            elif request.resource_type == "image" and urlsplit(request.url).hostname in image_hosts:
                route.continue_()
            else:
                route.abort()
        ctx.route("**/*", route_request)
        page=ctx.new_page()
        page.set_default_timeout(12000)
        errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.goto(addr)
        page.wait_for_timeout(1600)

        def wait_for_covers(timeout_ms=30000):
            # Trigger lazy images even when their cards are below the fold.
            page.evaluate("""
                () => document.querySelectorAll(".cover img").forEach(img => {
                    img.loading = "eager";
                    img.fetchPriority = "high";
                })
            """)
            try:
                page.wait_for_function("""
                    () => Array.from(document.querySelectorAll(".cover")).every(cover => {
                        const img = cover.querySelector("img");
                        // No img means there was no cover URL or every fallback URL failed.
                        return !img || (img.complete && img.naturalWidth > 0);
                    })
                """, timeout=timeout_ms)
            except PlaywrightTimeoutError:
                loaded = page.locator(".cover img").evaluate_all(
                    "(imgs) => imgs.filter(img => img.complete && img.naturalWidth > 0).length"
                )
                total = page.locator(".cover").count()
                print(f"Cover wait timed out: {loaded}/{total} covers loaded; recording continues.")
            page.evaluate("""
                async () => Promise.all(
                    Array.from(document.querySelectorAll(".cover img"))
                        .filter(img => img.complete && img.naturalWidth > 0)
                        .map(img => img.decode().catch(() => undefined))
                )
            """)

        def ask(text):
            box=page.locator("#input")
            box.press_sequentially(text,delay=54)
            with page.expect_response(addr+"/chat") as response:
                box.press("Enter")
            data=response.value.json()
            assert len(data["results"])==5
            expect(page.locator(".audit").last).to_be_visible()
            wait_for_covers()
            page.locator(".audit").last.evaluate("(el)=>el.scrollIntoView({block:'center',behavior:'smooth'})")
            page.wait_for_timeout(1400)
            return data["results"]

        ask("Я новичок, хочу что-нибудь спокойное")
        games=ask("На ПК, несложное, для одного")
        assert all(g["difficulty"]=="easy" and "PC" in g["platforms"] for g in games)
        page.locator(".audit summary").last.click()
        page.wait_for_timeout(2800)
        page.locator(".card").nth(5).evaluate("(el)=>el.scrollIntoView({block:'center',behavior:'smooth'})")
        page.wait_for_timeout(2300)
        button=page.locator('.survey button[value="4"]').last
        with page.expect_response(addr+"/feedback") as vote:
            button.click()
        assert vote.value.ok
        expect(page.locator(".survey").last).to_contain_text("Спасибо")
        page.wait_for_timeout(1200)
        page.locator("#newChat").click()
        games=ask("Хочу атмосферное, как Hollow Knight, но короче")
        assert all(g["hours"]<27 for g in games)
        page.locator(".audit summary").last.click()
        page.wait_for_timeout(2000)
        page.goto(addr+"/metrics")
        expect(page.locator("#rows details")).to_have_count(105)
        page.wait_for_timeout(3000)
        page.locator("#q").fill("инди, но без хоррора")
        expect(page.locator("#rows details")).to_have_count(1)
        page.locator("#rows details summary").click()
        page.wait_for_timeout(2200)
        page.set_viewport_size(dict(width=390,height=844))
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth+1")
        assert not errors,errors
        print("Browser checks passed. Test feedback used a temporary directory.")
        page.close()
        ctx.close()
        page.video.save_as(str(out/"GameMatch-v6.webm"))
        page.video.delete()
        browser.close()
    finally:
        proc.terminate()
        proc.wait(timeout=10)
