// ==UserScript==
// @name         AO3 Wrapped export
// @namespace    ao3-wrapped
// @version      2026-12-03
// @author       You
// @description  Adds a Tampermonkey menu command that exports your AO3 reading history to a JSON file for AO3 Wrapped
// @match        https://archiveofourown.org/users/*/readings*
// @grant        GM_registerMenuCommand
// @run-at       document-idle
// @noframes
// ==/UserScript==

// Adds an "Export AO3 Wrapped data" command to the Tampermonkey menu.
// It only reads your own AO3 History pages and saves a JSON file to your computer. It sends nothing anywhere.

(() => {
  const LIST = "ol.work.index.group > li[role=article]";
  const VISIT = "h4.viewed.heading";  // "Last visited: 03 Dec 2026 (Update available.) Visited 3 times"
  const DATE_RE = /\d{1,2} \w{3} \d{4}/;

  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const get_text_list = (elem, selector) => Array.from(elem.querySelectorAll(selector), (node) => node.textContent);
  const get_text = (elem, selector) => {
    const node = elem.querySelector(selector);
    return node ? node.textContent.trim() : "";
  };
  // AO3 leaves a stat out entirely when it is zero (e.g. no kudos yet)
  const get_number = (elem, selector) => parseInt(get_text(elem, selector).replace(/,/g, ""), 10) || 0;

  function download(data, filename) {
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
  }

  async function ao3WrappedExport() {
    const parts = location.pathname.split("/");
    if (parts.length !== 4 || parts[1] !== "users" || parts[3] !== "readings") {
      alert("Open your AO3 History page first.");
      return;
    }
    const user = parts[2];

    const year_input = prompt("Which year? (Leave blank for all years)", new Date().getFullYear());
    if (year_input === null) return;
    const year = year_input.trim() === "" ? null : parseInt(year_input.trim(), 10);
    if (year !== null && !year) return;
    const start_input = prompt("Which page to start from? (Default: 1)", "1");
    if (start_input === null) return;
    let page = parseInt(start_input, 10);
    if (!page || page < 0) page = 1;

    const fics = [];
    const deleted = [];
    let done = false;

    while (!done) {
      document.title = `Reading page ${page} (${fics.length} fics so far)`;
      let result_page;
      for (let i = 0; i < 5; i++) {
        result_page = await fetch(`/users/${user}/readings?page=${page}`, { credentials: "same-origin" });
        if (result_page.status == 429) {
          const wait = parseInt(result_page.headers.get("Retry-After")) || 60;
          await sleep(wait * 1000);
        } else {
          break;
        }
      }
      if (!result_page.ok) {
        alert(`Stopped at page ${page}: HTTP ${result_page.status}`);
        break;
      }
      const page_document = new DOMParser().parseFromString(await result_page.text(), "text/html");
      const list_items = page_document.querySelectorAll(LIST);
      if (!list_items.length) break;

      list_items.forEach((li, index) => {
        if (done) return;
        const date_elem = li.querySelector(VISIT);
        const date_text = date_elem ? date_elem.textContent : "";
        if (date_text.includes("Marked for Later")) return;
        const date_match = date_text.match(DATE_RE);
        if (!date_match) return;
        const visited_date = date_match[0];
        const visited_year = Number(visited_date.slice(-4));
        if (year !== null) {
          if (visited_year < year) {
            done = true;
            return;
          }
          if (visited_year > year) return;
        }

        const title_heading = li.querySelector("h4.heading");
        const is_deleted = li.classList.contains("deleted") || date_text.includes("Deleted work") ||
          (title_heading && title_heading.textContent.includes("Deleted work"));
        if (is_deleted) {
          deleted.push({ page: page, index: index, last_visited_date: visited_date });
          return;
        }
        if (!title_heading || title_heading.textContent === "Mystery Work") return;
        const title_info = title_heading.querySelector("a[href^='/works/']");
        if (!title_info) return;

        const href = title_info.getAttribute("href");
        const authors = get_text_list(li, "a[rel=author]");
        const words = li.querySelector("dd.words");
        const language = li.querySelector("dd.language");
        const rating = li.querySelector("span.rating");
        const category = li.querySelector("ul.required-tags span.category");
        const visits = date_text.match(/Visited\s+(once|\d+)/);
        let is_complete = null;
        if (li.querySelector("ul.required-tags span.complete-yes")) is_complete = true;
        else if (li.querySelector("ul.required-tags span.complete-no")) is_complete = false;

        fics.push({
          // fields read by AO3_Wrapped_2026.ipynb
          link: "archiveofourown.org" + href,
          title: title_info.textContent,
          rating: rating ? rating.textContent : "",
          authors: authors.length ? authors : ["Anonymous"],
          fandoms: get_text_list(li, "h5.fandoms a.tag"),
          relationships: get_text_list(li, "li.relationships"),
          characters: get_text_list(li, "li.characters"),
          freeforms: get_text_list(li, "li.freeforms"),
          language: language ? language.textContent : "",
          words: words ? (parseInt(words.textContent.replace(/,/g, "")) || 0) : 0,
          visited_date: visited_date,
          // extra fields (same as the V1 scraper)
          work_id: parseInt((href.match(/\/works\/(\d+)/) || [])[1], 10) || null,
          category: category ? (category.getAttribute("title") || category.textContent).trim() : "",
          warnings: get_text_list(li, "ul.tags li.warnings a.tag"),
          is_complete: is_complete,
          chapters: get_text(li, "dl.stats dd.chapters"),
          hits: get_number(li, "dl.stats dd.hits"),
          kudos: get_number(li, "dl.stats dd.kudos"),
          comments: get_number(li, "dl.stats dd.comments"),
          bookmarks: get_number(li, "dl.stats dd.bookmarks"),
          last_updated: (get_text(li, "div.header.module p.datetime").match(DATE_RE) || [""])[0],
          visited_count: visits ? (visits[1] === "once" ? 1 : parseInt(visits[1], 10)) : null,
          update_available: date_text.includes("Update available"),
          page: page,
        });
      });
      page++;
      await sleep(5000);
    }

    const name = `ao3_wrapped_${year || "full_history"}_readings`;
    download(fics, `${name}.json`);
    if (deleted.length) {
      await sleep(1000);
      download(deleted, `${name}_deleted.json`);
    }
    alert(`${fics.length} fics saved` + (deleted.length ? ` (+ ${deleted.length} deleted works in a second file).` : "."));
  }

  GM_registerMenuCommand("Export AO3 Wrapped data", ao3WrappedExport);
})();
