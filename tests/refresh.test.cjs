// Tests WebKit optionnels avec Playwright, sans dépendance pour le site.
const { webkit } = require("playwright");
const fs = require("fs"),
  path = require("path"),
  assert = require("assert/strict");
const root = path.resolve(__dirname, "..");
(async () => {
  const b = await webkit.launch({
    executablePath: process.env.ACTU_WEBKIT_EXECUTABLE,
    headless: true,
  });
  try {
    const p = await b.newPage({ viewport: { width: 390, height: 844 } });
    const errors = [];
    p.on("pageerror", (e) => errors.push(e.message));
    let newsRequests = 0, mangaRequests = 0;
    let failNews = false,
      failMangas = false;
    let data = {
      generatedAt: "2026-11-12T12:00:00Z",
      sources: [
        {
          id: "gnt",
          name: "Source test",
          group: "Tech",
          url: "https://example.com",
          ok: true,
        },
      ],
      articles: Array.from({ length: 80 }, (_, i) => ({
        source: "gnt",
        title: "Article de test " + i,
        url: "https://example.com/article/" + i,
        publishedAt: new Date(
          Date.parse("2026-11-12T12:00:00Z") - i * 60000,
        ).toISOString(),
      })),
    };
    const now = Date.parse(data.generatedAt) + 600000;
    await p.clock.install({ time: new Date(now) });
    await p.route("http://actu.test/**", async (r) => {
      let u = new URL(r.request().url()),
        f = path.join(root, u.pathname === "/" ? "index.html" : u.pathname);
      if (u.pathname === "/data/articles.json") {
        newsRequests++;
        if (failNews) return r.abort();
        return r.fulfill({ json: data });
      }
      if (u.pathname === "/data/mangas.json") {
        mangaRequests++;
        if (failMangas) return r.abort();
        return r.fulfill({
          json: {
            releaseWatch: { source: "mangabaka", checkedAt: data.generatedAt, lastSuccessAt: data.generatedAt,
              alerts: [{ slug: "example", number: "44" }] },
            mangas: [
              {
                source: "comix", slug: "example", title: "Test Comix", chapter: "Chapter 43",
                pageUrl: "https://comix.ws/title/abc-example",
                url: "https://comix.ws/title/abc-example", ok: false,
                firstSeenAt: "2026-11-11T12:00:00Z", publishedDate: null,
              },
              {
                source: "comix", slug: "isekai-walking",
                title: "Isekai Walking",
                pageUrl: "https://comix.ws/title/0q2k5-isekai-walking",
                url: "https://comix.ws/title/0q2k5-isekai-walking/c42",
                chapter: "Chapitre de test",
                publishedDate: "2026-11-12",
                sameDayCount: 2,
                ok: true,
              },
              {
                slug: "teto-x-egen.27899",
                title: "Teto X Egen",
                source: "otl",
                pageUrl: "https://otl.moe/series/teto-x-egen/",
                url: "https://otl.moe/read/teto-x-egen/31",
                chapter: "Chapitre 31",
                firstSeenAt: data.generatedAt,
                recentChapters: [
                  { url: "https://otl.moe/read/teto-x-egen/31", firstSeenAt: data.generatedAt },
                  { url: "https://otl.moe/read/teto-x-egen/30", firstSeenAt: data.generatedAt },
                ],
                ok: true,
              },
            ],
          },
        });
      }
      try {
        await r.fulfill({
          body: fs.readFileSync(f),
          contentType:
            {
              ".html": "text/html",
              ".js": "application/javascript",
              ".css": "text/css",
              ".json": "application/json",
              ".woff2": "font/woff2",
              ".png": "image/png",
              ".jpg": "image/jpeg",
              ".svg": "image/svg+xml",
            }[path.extname(f)] || "application/octet-stream",
        });
      } catch {
        await r.fulfill({ status: 404, body: "" });
      }
    });
    await p.goto("http://actu.test/");
    await p.waitForFunction(() => state.data && state.mangas);
    const nextNewsRequest = newsRequests + 1;
    const nextMangaRequest = mangaRequests + 1;
    await p.evaluate(() => dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true })));
    await p.waitForFunction(() => !state.loading && !state.mangaLoading);
    assert.equal(newsRequests, nextNewsRequest);
    assert.equal(mangaRequests, nextMangaRequest);
    failNews = true;
    await p.evaluate(() => load());
    assert.match(
      await p.locator("#notice").innerText(),
      /Actualisation.*impossible/,
    );
    await p.evaluate(() => loadMangas());
    assert.equal(await p.locator("#notice").isVisible(), true);
    assert.match(
      await p.locator("#notice").innerText(),
      /Actualisation.*impossible/,
    );
    await p.evaluate(() => render());
    assert.equal(await p.locator("#notice").isVisible(), true);
    failNews = false;
    await p.evaluate(() => load());
    assert.doesNotMatch(
      await p.locator("#notice").innerText(),
      /Actualisation.*impossible/,
    );
    for (const colorScheme of ["dark", "light"]) {
      await p.emulateMedia({ colorScheme });
      const backgrounds = await p.evaluate(() =>
        ["body", ".article-list", "#sources-dialog"].map(selector =>
          getComputedStyle(document.querySelector(selector)).backgroundColor));
      assert.deepEqual(backgrounds, colorScheme === "dark"
        ? Array(3).fill("rgb(0, 0, 0)")
        : ["rgb(244, 245, 248)", "rgb(255, 255, 255)", "rgb(255, 255, 255)"]);
    }
    // À largeur égale, seule la fenêtre courte passe en mode compact.
    for (const height of [900, 678, 560, 900]) {
      await p.setViewportSize({ width: 466, height });
      const compact = height < 900;
      const list = await p.locator(".article-list").first().boundingBox();
      assert.equal(list.width, compact ? 466 : 442);
      assert.equal(await p.evaluate(() => document.documentElement.scrollWidth), 466);
      const row = p.locator(".article").first();
      assert.ok((await row.boundingBox()).height >= 44);
      assert.equal(await row.evaluate(e => getComputedStyle(e).paddingTop), compact ? "5px" : "8px");
      assert.equal(await row.locator(".article-title").evaluate(e => getComputedStyle(e).fontSize), "12px");
    }
    assert.equal(await p.locator(".toolbar #updated").count(), 0);
    for (const width of [320, 1280, 390]) {
      await p.setViewportSize({ width, height: 844 });
      await p.evaluate(() => scrollTo(0, 450));
      await p.waitForFunction(() => document.querySelector(".toolbar").getBoundingClientRect().bottom <= 0);
      await p.evaluate(() => scrollTo(0, 310));
      await p.waitForFunction(() => document.querySelector(".toolbar").getBoundingClientRect().top >= 0);
      assert.ok((await p.locator(".toolbar").boundingBox()).y < 20);
      await p.evaluate(() => scrollTo(0, 0));
      await p.waitForFunction(() => scrollY === 0);
    }
    // Position and keyboard focus survive insertion above the article being read.
    await p.locator(".article").nth(35).focus();
    await p.waitForFunction(() => document.activeElement.getBoundingClientRect().bottom <= innerHeight);
    await p.evaluate(() => {
      const e = document.activeElement;
      window.anchor = {
        key: e.dataset.key,
        top: e.getBoundingClientRect().top,
        node: e,
      };
    });
    const source = data.sources.find((s) => s.group === "Tech").id;
    data = {
      ...data,
      generatedAt: new Date(now).toISOString(),
      articles: [
        {
          source,
          title: "Nouvel article de test",
          url: "https://example.com/new-test",
          publishedAt: new Date(now - 1000).toISOString(),
        },
        ...data.articles,
      ],
    };
    await p.evaluate(() => load());
    const anchor = await p.evaluate(() => {
      const e = [...document.querySelectorAll(".article")].find(
        (e) => e.dataset.key === window.anchor.key,
      );
      return {
        delta: e.getBoundingClientRect().top - window.anchor.top,
        same: e === window.anchor.node,
        focused: e === document.activeElement,
      };
    });
    assert.ok(Math.abs(anchor.delta) <= 2, JSON.stringify(anchor));
    assert.equal(anchor.same, true);
    assert.equal(anchor.focused, true);
    // If the first visible item expires, keep a surviving visible neighbour in place.
    await p.evaluate(() => {
      const visible = [...document.querySelectorAll(".article")].filter(
        (e) =>
          e.getBoundingClientRect().bottom > 0 &&
          e.getBoundingClientRect().top < innerHeight,
      );
      window.removed = visible[0].dataset.key;
      window.neighbour = {
        key: visible[1].dataset.key,
        top: visible[1].getBoundingClientRect().top,
      };
    });
    const removed = await p.evaluate(() => window.removed);
    data = {
      ...data,
      articles: data.articles.filter((a) => new URL(a.url).href !== removed),
    };
    await p.evaluate(() => load());
    assert.ok(
      Math.abs(
        await p.evaluate(
          () =>
            [...document.querySelectorAll(".article")]
              .find((e) => e.dataset.key === window.neighbour.key)
              .getBoundingClientRect().top - window.neighbour.top,
        ),
      ) <= 2,
    );
    await p.evaluate(() => scrollTo(0, 0));
    data = {
      ...data,
      sources: [...data.sources, { id: "boulet", name: "Bouletcorp", group: "BD", url: "https://example.com/bd", ok: true }],
      articles: [
        { source: "boulet", title: "BD ancienne", url: "https://example.com/strip", publishedAt: "2026-10-10T12:00:00Z" },
        {
          source,
          title: "Encore une nouveauté",
          url: "https://example.com/top-test",
          publishedAt: new Date(now - 500).toISOString(),
        },
        ...data.articles,
      ],
    };
    await p.evaluate(() => load());
    assert.equal(await p.evaluate(() => scrollY), 0);
    await p.locator('[data-group="BD"]').click();
    assert.equal(await p.locator("#feed .article-list").count(), 1);
    assert.equal(await p.locator("#feed .day-section, #feed .day-heading").count(), 0);
    assert.deepEqual(await p.locator("#feed .article-source + .article-time").allTextContents(),
      ["12/11/2026", "11/11/2026", "10/10/2026", "Date inconnue"]);
    const alert = p.locator(".release-alert");
    assert.match(await alert.innerText(), /MangaBaka recense 44 chapitres.*non confirmée/);
    assert.equal(await alert.getAttribute("href"), "https://comix.ws/title/abc-example");
    assert.match(await p.locator("#manga-feed").innerText(), /Comix indisponible/);
    const comix = p.locator("#feed").getByRole("link", { name: /Test Comix/ });
    assert.equal(await comix.getAttribute("href"), "https://comix.ws/title/abc-example");
    assert.equal(await comix.locator(".article-source").innerText(), "Comix");
    assert.equal(await comix.locator(".article-title").innerText(), "Chapter 43 — Test Comix");
    const datedManga = p.getByRole("link", { name: /Isekai Walking/ });
    const undatedManga = p.getByRole("link", { name: /Teto X Egen/ });
    for (const [link, description] of [
      [datedManga, "2 chapitres publiés aujourd’hui"],
      [undatedManga, "2 chapitres détectés aujourd’hui"],
    ]) {
      assert.equal(await link.locator(".chapter-star").innerText(), "★");
      assert.match(await link.ariaSnapshot(), /link/);
      const id = await link.getAttribute("aria-describedby");
      assert.equal(await p.locator(`[id="${id}"]`).textContent(), description);
      assert.ok((await link.getAttribute("title")).startsWith(description));
    }
    assert.equal(await undatedManga.getAttribute("rel"), "noopener noreferrer");
    assert.equal(await datedManga.getAttribute("rel"), "noopener noreferrer");
    const series = "https://comix.ws/title/0q2k5-isekai-walking";
    assert.equal(await datedManga.getAttribute("href"), series);
    assert.match(await datedManga.innerText(), /Chapitre de test/);
    // Intercepter le nouvel onglet sans contacter le site externe.
    await p.context().route("https://comix.ws/**", route =>
      route.fulfill({ contentType: "text/html", body: "<title>Test</title>" }));
    const [popup] = await Promise.all([p.waitForEvent("popup"), datedManga.click()]);
    await popup.waitForLoadState();
    assert.equal(popup.url(), series);
    assert.equal(await popup.evaluate(() => window.opener === null), true);
    assert.equal(await popup.evaluate(() => document.referrer), "");
    await popup.close();
    assert.equal(await undatedManga.getAttribute("href"), "https://otl.moe/read/teto-x-egen/31");
    assert.equal(await p.locator(".manga-article").count(), 3);
    for (const width of [320, 1280, 390]) {
      await p.setViewportSize({ width, height: 844 });
      assert.equal(await p.evaluate(() => document.documentElement.scrollWidth), width);
      assert.equal(await p.locator(".chapter-star:visible").count(), 2);
    }
    failMangas = true;
    await p.evaluate(() => loadMangas());
    await p.evaluate(() => load());
    assert.match(await p.locator("#manga-feed").innerText(), /indisponibles/);
    assert.ok((await p.locator(".manga-article").count()) > 0);
    failMangas = false;
    await p.evaluate(() => loadMangas());
    // A future publication replaces an expired one without changing the count.
    const boundary = now + 60000;
    data = {
      generatedAt: new Date(boundary).toISOString(),
      sources: [
        {
          id: "gnt",
          name: "Ancienne source",
          group: "Tech",
          url: "https://example.com/old",
          ok: true,
        },
        {
          id: "clubic",
          name: "Nouvelle source",
          group: "Tech",
          url: "https://example.com/new",
          ok: true,
        },
      ],
      articles: [
        {
          source: "gnt",
          title: "Expire bientôt",
          url: "https://example.com/expiry",
          publishedAt: new Date(boundary - 48 * 3600000 + 1000).toISOString(),
        },
        {
          source: "clubic",
          title: "Publication future",
          url: "https://example.com/future",
          publishedAt: new Date(boundary + 2000).toISOString(),
        },
      ],
    };
    await p.locator('[data-group="Tech"]').click();
    await pageClock(boundary);
    await p.evaluate(() => load());
    assert.equal(
      await p.locator(".article-title").innerText(),
      "Expire bientôt",
    );
    await p.locator("#show-sources").click();
    assert.match(await p.locator("#sources-title + #updated").innerText(), /^\d+ (min|h)$/);
    assert.match(
      await p.locator(".source-row").first().innerText(),
      /1 article/,
    );
    const activeSource = p.locator(".source-row").first();
    await activeSource.focus();
    const focusedSource = await activeSource.getAttribute("href");
    data.generatedAt = new Date(boundary + 1000).toISOString();
    await p.evaluate(() => load());
    assert.equal(await p.evaluate(() => document.activeElement.href), focusedSource);
    await p.keyboard.press("Escape");
    await p.waitForFunction(() => document.activeElement.id === "show-sources");
    await p.locator("#show-sources").click();
    await p.mouse.click(1, 1);
    await p.waitForFunction(() => !document.querySelector("dialog").open && document.activeElement.id === "show-sources");
    await pageClock(boundary + 3000);
    await p.evaluate(() => render());
    assert.equal(
      await p.locator(".article-title").innerText(),
      "Publication future",
    );
    await p.locator("#show-sources").click();
    assert.match(
      await p.locator(".source-row").first().innerText(),
      /Aucune nouveauté/,
    );
    assert.match(
      await p.locator(".source-row").last().innerText(),
      /1 article/,
    );
    await p.keyboard.press("Escape");
    // Midnight resets local day counters even if no network response changed.
    const midnight = await p.evaluate(() => {
      const d = new Date();
      d.setHours(24, 0, 0, 0);
      return d.getTime();
    });
    await pageClock(midnight);
    await p.evaluate(() => render());
    assert.equal(
      await p.locator('[data-group="Tech"] .tab-count').innerText(),
      "0",
    );
    await p.locator('[data-group="BD"]').click();
    assert.equal(await p.locator(".chapter-star").count(), 0);

    // An initial news failure must not hide successfully loaded manga data.
    failNews = true;
    await p.reload();
    await p.waitForFunction(() => state.newsError && state.mangas);
    assert.match(await p.locator("#notice").innerText(), /Impossible de charger les actualités/);
    await p.getByRole("button", { name: "Sources", exact: true }).click();
    const dialog = p.getByRole("dialog", { name: "Sources", exact: true });
    assert.match(await dialog.innerText(), /Impossible de charger les sources/);
    await dialog.getByRole("button", { name: "Fermer" }).click();
    assert.equal(await dialog.isVisible(), false);
    assert.equal(await p.evaluate(() => document.activeElement.id), "show-sources");
    await p.locator('[data-group="BD"]').click();
    assert.equal(await p.locator(".manga-article").count(), 3);
    await p.locator('[data-group="Tech"]').click();
    assert.equal(await p.locator(".manga-article").count(), 0);
    failNews = false;
    await p.evaluate(() => load());
    assert.ok(await p.locator("#feed .article").count());
    async function pageClock(time) {
      await p.clock.setSystemTime(new Date(time));
    }

    assert.deepEqual(errors, []);
    console.log(
      "WebKit: history restore, partial failures, recovery, dialog, focus, scroll and manga fallback: OK",
    );
  } finally {
    await b.close();
  }
})();
