"""Tests for the site tracker: python sites/test_track.py

Every site here is fictional and nothing goes over the internet: the function that downloads pages is replaced.
"""
import contextlib
import io
import json
import pathlib
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import track  # noqa: E402

WEB, ASKED = {}, []
LONG = "<p>Plan campaigns &amp; report results.</p>" * 20


def fake(url):
    ASKED.append(url)
    page = WEB.get(url, (404, ""))
    if isinstance(page, Exception):
        raise page
    return (page[0], page[2] if len(page) > 2 else url, page[1])


def run(*args):
    out, sys.argv = io.StringIO(), ["track.py", *args]
    with contextlib.redirect_stdout(out):
        out.reconfigure = lambda **k: None
        try:
            code = track.main()
        except SystemExit as e:
            code = e.code
    return code, out.getvalue()


class Tracker(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for name in ("SITES", "SEEN", "LATEST", "STATUS", "ADS"):
            setattr(track, name, pathlib.Path(folder.name) / getattr(track, name).name)
        track.download, track.PAUSE = fake, 0
        for store in (WEB, track.robots, track.last_visit):
            store.clear()
        ASKED.clear()
        self.greenhouse([("1", "Marketing Manager", "Remote"), ("2", "Data Engineer", "Berlin"), ("3", "SEO Lead", "")])

    def greenhouse(self, jobs):
        WEB["https://boards-api.greenhouse.io/v1/boards/acme/jobs?content=true"] = (200, json.dumps({"jobs": [
            {"id": i, "title": t, "absolute_url": f"https://acme.example/{i}", "company_name": "Acme", "location": {"name": p}, "first_published": "2026-11-02T08:00:00Z",
             "content": LONG.replace("<", "&lt;").replace(">", "&gt;")} for i, t, p in jobs]}))

    def test_robots_rules(self):
        rules, pause = track.robots_rules("User-agent: other\nDisallow: /\n\nUser-agent: a\nUser-agent: *\nCrawl-delay: 5\nDisallow: /private # no\nDisallow: /*/apply$\nAllow: /private/jobs\nDisallow:")
        self.assertEqual(pause, 5)
        for path, allowed in (("/", True), ("/private", False), ("/private/jobs/1", True), ("/job/apply", False), ("/job/apply/now", True)):
            self.assertEqual(track.robots_allow(rules, path), allowed, path)

    def test_refusals(self):
        WEB.update({"https://no.example/robots.txt": (200, "User-agent: *\nDisallow: /jobs"), "https://no.example/jobs": (200, "secret"),
                    "https://door.example/jobs": (403, ""), "https://login.example/jobs": (200, "Sign in", "https://login.example/login?next=jobs"),
                    "https://human.example/jobs": (200, "<title>Just a moment...</title>"),
                    "https://away.example/jobs": (200, "x", "https://no.example/jobs"), "https://down.example/robots.txt": (503, "")})
        for host, words in (("no", "robots.txt"), ("door", "turns bots away"), ("login", "needs a login"), ("human", "human"), ("away", "robots.txt")):
            code, text = run("check", f"https://{host}.example/jobs")
            self.assertEqual((code, "NOT ALLOWED" in text, words in text), (2, True, True), text)
        self.assertNotIn("https://no.example/jobs", ASKED)  # it asked for the rules and went no further
        self.assertIn("NO JOBS READ", run("check", "https://down.example/jobs")[1])
        self.assertNotIn("https://down.example/jobs", ASKED)
        code, text = run("add", "https://no.example/jobs", "--name", "No")
        self.assertIn("not added", str(code))
        self.assertFalse(track.SITES.exists())

    def test_a_platform_api_that_refuses_bots_is_respected(self):
        WEB["https://boards-api.greenhouse.io/robots.txt"] = (200, "User-agent: *\nDisallow: /")
        self.assertIn("NOT ALLOWED", run("check", "https://job-boards.greenhouse.io/acme")[1])

    def test_platforms(self):
        WEB["https://api.lever.co/v0/postings/acme?mode=json"] = (200, json.dumps([{"id": "a-1", "text": "Editor", "hostedUrl": "https://jobs.lever.co/acme/a-1", "workplaceType": "remote",
                                                                                "categories": {"location": "Colombo"}, "createdAt": 1793600000000, "description": LONG, "lists": [{"text": "You have", "content": "<li>SEO"}]}]))
        WEB["https://api.ashbyhq.com/posting-api/job-board/acme"] = (200, json.dumps({"jobs": [{"id": "b", "title": "Writer", "jobUrl": "https://jobs.ashbyhq.com/acme/b", "location": "Kandy", "publishedAt": "2026-11-01T00:00:00Z"},
                                                                                            {"id": "c", "title": "Hidden", "jobUrl": "https://jobs.ashbyhq.com/acme/c", "isListed": False}]}))
        WEB["https://acme.example/careers"] = (200, '<script src="https://boards.greenhouse.io/embed/job_board/js?for=acme"></script>')
        for url, method, count, first in (("https://job-boards.greenhouse.io/acme/jobs/1", "greenhouse", 3, "Marketing Manager"), ("https://acme.example/careers", "greenhouse", 3, "Marketing Manager"),
                                          ("https://jobs.lever.co/acme", "lever", 1, "Editor"), ("https://jobs.ashbyhq.com/acme", "ashby", 1, "Writer")):
            site, jobs, _ = track.work_out(url)
            self.assertEqual((site["method"], site["board"], len(jobs), jobs[0]["title"]), (method, "acme", count, first))
            self.assertRegex(jobs[0]["posted"], r"^2026-\d\d-\d\d$")
        self.assertEqual(track.work_out("https://jobs.lever.co/acme")[1][0]["location"], "Colombo (remote)")

    def test_feed_but_not_the_news_feed(self):
        WEB["https://board.example/jobs.rss"] = (200, '<?xml version="1.0" encoding="UTF-8"?><rss><channel><title>x</title><item><title>Café Manager</title><link>https://board.example/j/9</link><guid>9</guid>'
                                                 "<pubDate>Mon, 02 Nov 2026 08:00:00 GMT</pubDate><description>Run it</description></item></channel></rss>")
        WEB["https://board.example/"] = (200, '<link rel="alternate" type="application/rss+xml" title="Jobs" href="/jobs.rss">')
        WEB["https://news.example/"] = (200, '<link rel="alternate" type="application/rss+xml" title="Our news" href="/news.rss">')
        site, jobs, sure = track.work_out("https://board.example/")
        self.assertEqual((site["url"], sure, jobs[0]["title"], jobs[0]["posted"]), ("https://board.example/jobs.rss", False, "Café Manager", "2026-11-02"))
        self.assertIn("NO JOBS READ", run("check", "https://news.example/")[1])
        WEB["https://bad.example/f"] = (200, '<?xml version="1.0"?><!DOCTYPE rss [<!ENTITY a "aaaa">]><rss><item><title>&a;</title></item></rss>')
        self.assertRaises(track.Problem, track.read, {"method": "feed", "url": "https://bad.example/f"})

    def test_published_postings(self):
        post = lambda n: {"@type": "JobPosting", "title": f"Role {n}", "url": f"/v/{n}", "identifier": {"value": n}, "hiringOrganization": {"name": "Acme"}, "validThrough": "2099-01-31T00:00",
                          "jobLocation": {"address": {"addressLocality": "Galle", "addressCountry": {"name": "Sri Lanka"}}}, "description": "&lt;p&gt;Work&lt;/p&gt;"}
        WEB["https://p.example/v"] = (200, f'<script type="application/ld+json">{json.dumps({"@graph": [post(1), post(2)]})}</script>')
        site, jobs, sure = track.work_out("https://p.example/v")
        self.assertEqual((site["method"], sure, jobs[1]["ref"], jobs[1]["location"], jobs[1]["closes"], jobs[1]["url"], jobs[1]["text"]),
                         ("postings", True, "2", "Galle, Sri Lanka", "2099-01-31", "https://p.example/v/2", "Work"))

    def test_links(self):
        WEB["https://l.example/careers"] = (200, """<a href="/careers/marketing-jobs">Marketing jobs</a> <a href="/about/team">Our team</a>
            <a href="/careers/brand-manager"><h3>Brand Manager</h3> Galle</a> <a href="/careers/brand-manager">Apply now</a> <a href="/careers/copy-writer#top">Copy Writer</a>""")
        site, jobs, sure = track.work_out("https://l.example/careers")
        self.assertEqual((site["method"], sure, [j["title"] for j in jobs]), ("links", False, ["Brand Manager", "Copy Writer"]))
        self.assertEqual([j["title"] for j in track.read({"url": "https://l.example/careers", **site})], ["Brand Manager", "Copy Writer"])
        WEB["https://q.example/jobs"] = (200, '<a href="/job/view?id=7&amp;x=1">Sales Lead</a><a href="/job/view?id=8">Sales Head</a>')
        self.assertEqual([j["ref"] for j in track.read({"url": "https://q.example/jobs", **track.work_out("https://q.example/jobs")[0]})], ["7", "8"])
        WEB["https://many.example/jobs"] = (200, "".join(f'<a href="/companies/c{n}/jobs/{n}-role">Role number {n}</a>' for n in range(4)))
        self.assertEqual(len(track.work_out("https://many.example/jobs")[1]), 4)
        self.assertEqual(len(track.work_out("https://l.example/careers", "/careers/copy-writer")[1]), 1)
        WEB["https://js.example/jobs"] = (200, '<div id="root"></div>')
        self.assertIn("in the browser", run("check", "https://js.example/jobs")[1])

    def test_json_over_pages(self):
        for n in (1, 2):
            WEB[f"https://d.example/api?p={n}"] = (200, json.dumps({"data": {"jobs": [{"n": n, "t": f"Job {n}", "c": {"name": "Acme"}}]}}))
        site = {"method": "json", "url": "https://d.example/api?p={page}", "pages": 2, "items": "data.jobs", "fields": {"id": "n", "title": "t", "employer": "c.name"}, "job_url": "https://d.example/j/{id}"}
        self.assertEqual([(j["ref"], j["employer"], j["url"]) for j in track.read(site)], [("1", "Acme", "https://d.example/j/1"), ("2", "Acme", "https://d.example/j/2")])
        self.assertRaises(track.Problem, track.read, {**site, "items": "data.nothing"})

    def test_a_week_of_runs(self):
        url = "https://job-boards.greenhouse.io/acme"
        code, text = run("add", url, "--name", "Acme Careers", "--words", "marketing, seo", "--places", "remote")
        self.assertEqual((code, "3 job(s) listed, 2 pass" in text), (0, True), text)  # SEO Lead names no place, so it is kept
        self.assertIn("already track", str(run("add", url, "--name", "Acme careers")[0]))
        run("fetch", "--site", "acme-careers")
        self.assertFalse(track.LATEST.exists() or track.SEEN.exists())  # a trial saves nothing
        latest = lambda: [j["id"] for j in json.loads(track.LATEST.read_text(encoding="utf-8"))]
        run("fetch", "--mark")
        self.assertEqual(latest(), ["acme-careers:1", "acme-careers:3"])
        first = json.loads(track.LATEST.read_text(encoding="utf-8"))[0]
        self.assertEqual((first["site"], first["employer"], pathlib.Path(first["advert"]).read_text(encoding="utf-8")[:32]), ("Acme Careers", "Acme", "Plan campaigns & report results."))
        self.greenhouse([("1", "Marketing Manager", "Remote"), ("4", "Marketing Manager", "Remote"), ("5", "Marketing Analyst", "Remote")])
        run("fetch", "--mark")
        self.assertEqual(latest(), ["acme-careers:5"])  # 4 is number 1 posted again
        WEB["https://l2.example/jobs"] = (200, '<a href="/jobs/marketer-one">Marketer one</a><a href="/jobs/marketer-two">Marketer two</a>')
        run("add", "https://l2.example/jobs", "--name", "Second", "--only-new")
        self.greenhouse([])
        text = run("fetch", "--mark")[1]
        self.assertIn("OK      Acme Careers: 0 listed", text)  # no openings is an answer, not a problem
        self.assertNotIn("PROBLEM", text)
        self.assertIn("OK      Second: 2 listed, 2 pass your words and places, 0 new", text)
        WEB["https://l2.example/jobs"] = (200, "<p>New design</p>")
        for _ in range(2):  # it keeps saying so
            self.assertIn("PROBLEM Second: it listed 2 job(s) last time and none now", run("fetch", "--mark")[1])
        WEB["https://boards-api.greenhouse.io/v1/boards/acme/jobs?content=true"] = track.Problem("the site could not be reached (TimeoutError)")
        self.assertIn("could not be reached", run("fetch", "--mark")[1])
        self.assertIn("problem: the site could not be reached", run("list")[1])
        run("remove", "acme-careers")
        self.assertIn("1 site(s) tracked", run("list")[1])

    def test_broad_regions_are_kept(self):
        for place, kept in (("Europe", True), ("LATAM,  Canada", True), ("APAC", True), ("Berlin", True), ("", True), ("USA", False), ("Remote", False), ("Eureka, Peru", False)):
            self.assertEqual(track.wanted({"words": [], "places": ["berlin", "germany"]}, {"title": "x", "location": place}), kept, place)

    def test_other_languages(self):
        for path in ("stellenangebote", "offres-emploi", "empleos", "vagas", "lavoro", "vacatures"):
            WEB[f"https://{path}.example/{path}"] = (200, f'<a href="/{path}/eins-zwei">Pflegekraft Köln</a><a href="/{path}/drei-vier">Médecin généraliste</a>')
            self.assertEqual([j["title"] for j in track.work_out(f"https://{path}.example/{path}")[1]], ["Pflegekraft Köln", "Médecin généraliste"])
        WEB["https://xn--kln-sna.example/jobs/k%C3%B6ln?q=%C3%A4rzte"] = (200, "<p>Ärztin gesucht</p>")
        self.assertIn("Ärztin", run("advert", "https://köln.example/jobs/köln?q=ärzte")[1])
        self.assertEqual(track.plain_address("https://a.example/x%20y?p={page}"), "https://a.example/x%20y?p={page}")
        run("add", "https://vagas.example/vagas", "--name", "求人サイト")
        self.assertEqual(json.loads(track.SITES.read_text(encoding="utf-8"))[0]["id"], "vagas-example")

    def test_starters(self):
        jobs = lambda *rows: (200, json.dumps({"jobs": [{"guid": f"https://h.example/{n}", "title": t, "companyName": "Acme", "locationRestrictions": p, "pubDate": 1797936190, "expiryDate": 1803120190,
                                                        "applicationLink": f"https://h.example/{n}?utm=api", "description": LONG} for n, t, p in rows]}))
        page = "https://himalayas.app/jobs/api/search?q={}&sort=recent&country=CA"
        WEB.update({page.format("home%20nurse"): jobs((1, "Home Nurse", ["Canada", "Peru"]), (2, "Home Nurse Lead", ["Peru"]), (3, "Home nurse", [])),
                    page.format("carer"): jobs((1, "Home Nurse", ["Canada", "Peru"]), (4, "Baker", ["Canada"]))})
        WEB["https://www.arbeitnow.com/api/job-board-api?page=1"] = (200, json.dumps({"data": [{"slug": "a-1", "title": "Carer (m/w/d)", "company_name": "B", "location": "Berlin", "remote": True, "created_at": 1797823629, "url": "https://b.example/1"}]}))
        WEB["https://www.arbeitnow.com/api/job-board-api?page=2"] = (200, '{"data": []}')
        WEB["https://remoteok.com/api"] = (200, json.dumps([{"legal": "terms"}, {"id": "7", "position": "Carer", "company": "C", "location": "Worldwide", "date": "2026-12-17T11:20:08+00:00", "url": "https://r.example/7"}]))
        self.assertIn("give --words", str(run("start", "all")[0]))
        self.assertIn("no starter is called nope", str(run("start", "nope", "--words", "x")[0]))
        self.assertIn("two-letter", str(run("start", "himalayas", "--words", "x", "--country", "Canada")[0]))
        code, text = run("start", "all", "--words", "home nurse, carer", "--places", "canada, remote", "--country", "ca")
        self.assertEqual(code, 1)  # Jobicy has no page here: the others are added all the same
        self.assertIn("PROBLEM Jobicy was not added", text)
        self.assertIn("ADDED himalayas: 4 job(s) listed, 3 pass", text)
        self.assertIn("SKIPPED himalayas", run("start", "himalayas", "--words", "x")[1])
        self.assertIn("you track this one", run("starters")[1])
        run("fetch", "--mark")
        found = {j["title"]: j for j in json.loads(track.LATEST.read_text(encoding="utf-8"))}
        self.assertEqual({t: (j["site"], j["location"]) for t, j in found.items()}, {"Home Nurse": ("Himalayas", "Canada, Peru"), "Home Nurse Lead": ("Himalayas", "Peru"), "Home nurse": ("Himalayas", ""),
                                                                                    "Carer (m/w/d)": ("Arbeitnow", "Berlin (remote)"), "Carer": ("Remote OK", "Worldwide")})
        self.assertEqual((found["Home Nurse"]["url"], found["Home Nurse"]["posted"]), ("https://h.example/1?utm=api", "2026-12-22"))
        WEB[page.format("home%20nurse")] = WEB[page.format("carer")] = jobs()
        self.assertNotIn("PROBLEM Himalayas", run("fetch", "--mark")[1])  # a search may find nothing

    def test_a_company_with_no_openings_today_can_be_tracked(self):
        self.greenhouse([])
        url = "https://job-boards.greenhouse.io/acme"
        code, text = run("check", url)
        self.assertEqual((code, "WORKS" in text, "no openings today" in text), (0, True, True), text)
        self.assertEqual(run("add", url, "--name", "Acme")[0], 0)
        self.greenhouse([("1", "Marketing Manager", "Remote")])
        self.assertIn("1 new", run("fetch", "--mark")[1])

    def test_a_redirect_on_the_same_site_is_checked_too(self):
        WEB.update({"https://same.example/robots.txt": (200, "\ufeffUser-agent: *\nDisallow: /private"),
                    "https://same.example/careers": (200, '<a href="/jobs/one-role">One role</a><a href="/jobs/two-role">Two role</a>', "https://same.example/private/jobs")})
        self.assertIn("NOT ALLOWED", run("check", "https://same.example/careers")[1])

    def test_same_title_without_an_employer_is_not_the_same_job(self):
        WEB["https://many.example/jobs"] = (200, "".join(f'<a href="/companies/c{n}/jobs/{n}-role">Software Engineer</a>' for n in range(3)))
        run("add", "https://many.example/jobs", "--name", "Many")
        self.assertIn("3 new", run("fetch", "--mark")[1])
        self.assertIn("0 new", run("fetch", "--mark")[1])

    def test_links_cannot_carry_commands(self):
        for bad in ("https://x.example/a;calc", "https://x.example/$(calc)", "https://x.example/`calc`", "https://x.example/\"|calc", "https://x.example/'&calc", "https://x.example/a\ncalc", "https://x.example/%PATH%<>^(){}!\\"):
            self.assertNotRegex(track.job(1, "t", bad)["url"], r"[\s;$`\"'|<>^(){}!\\]")
        for no in ("javascript:alert(1)", "file:///c:/x", "https://$(calc).example/", "https://me@x.example/", "https://x.example;calc/", "https://[bad/", "x"):
            self.assertEqual(track.job(1, "t", no)["url"], "", no)
        same = "https://x.example/jobs/9?utm_source=api&a=b%20c#top"
        self.assertEqual(track.job(1, "t", same)["url"], same)
        track.save(track.LATEST, [{"id": "acme:9", "url": "https://x.example/9"}])
        WEB["https://x.example/9"] = (200, "<p>The advert</p>")
        self.assertIn("The advert", run("advert", "acme:9")[1])
        self.assertIn("no job with this ID", str(run("advert", "acme:8")[0]))

    def test_hidden_characters_are_removed(self):
        found = track.job(1, "\x1b[31mBoss\x1b]0;hi\x07\u202e \U000e0041ok", "", text="<p>Nurse\x1b[2J\u200b</p><p>می\u200cخواهم</p>")
        self.assertEqual((found["title"], found["text"]), ("[31mBoss]0;hi ok", "Nurse[2J\nمی\u200cخواهم"))

    def test_broken_pages_are_quick_and_harmless(self):
        start = time.monotonic()
        for piece in ("<script>", "<script", "<", "<!---->", "<!--", "<link ", "<svg><", "<a href='http://[x'>y", "<br", "</script", "<nav></", "&lt;"):
            page = piece * 40_000
            WEB["https://h.example/jobs"] = (200, page)
            track.plain(page), track.clean(page), track.postings(page)
            self.assertIn("RESULT", run("check", "https://h.example/jobs")[1])
        WEB["https://h.example/jobs"] = (200, '<script type="application/ld+json">' + "[" * 200_000 + "</script>")
        self.assertIn("RESULT", run("check", "https://h.example/jobs")[1])
        track.robots_allow([(False, "/" + "*a" * 200 + "b")], "/" + "a" * 2000)
        self.assertLess(time.monotonic() - start, 40)

    def test_one_bad_site_does_not_stop_the_others(self):
        site = {"name": "Bad", "url": "https://bad.example/j", "method": "json", "fields": {"id": "i", "title": "t", "posted": "p", "url": "u"}}
        track.save(track.SITES, [{**site, "id": "a"}, {**site, "id": "b", "url": "https://bad.example/deep"}, {**site, "id": "c", "url": "https://ok.example/j"}])
        WEB["https://bad.example/j"] = (200, '[{"i": 1, "t": "x", "p": 1e400}]')
        WEB["https://bad.example/deep"] = (200, "[" * 200_000)
        WEB["https://ok.example/j"] = (200, json.dumps([{"i": "x" * 5000, "t": "Long ID", "u": "https://ok.example/1"}]))
        text = run("fetch", "--mark")[1]
        self.assertEqual((text.count("PROBLEM Bad"), "1 listed" in text), (2, True), text)

    def test_addresses_that_are_not_public(self):
        for url in ("http://127.0.0.1/", "http://localhost:8477/", "file:///c:/x", "http://192.168.1.1/", "http://[::1]/", "http://[bad"):
            self.assertFalse(track.public(url), url)
        for text, good in (("64:ff9b::7f00:1", False), ("2002:7f00:1::", False), ("::ffff:10.0.0.1", False), ("224.0.0.1", False), ("169.254.169.254", False), ("64:ff9b::808:808", True), ("8.8.8.8", True), ("2606:4700::1111", True)):
            self.assertEqual(track.global_address(text), good, text)


if __name__ == "__main__":
    unittest.main()
