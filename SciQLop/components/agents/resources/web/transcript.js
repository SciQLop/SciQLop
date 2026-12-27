/* Renders the transcript model pushed by TranscriptBridge (web_view.py).
 * Python owns render-worthy state (the coalescing timer, what is open),
 * this file only turns the latest model into DOM and reports user gestures
 * (open, copy, try again, link clicks) back to Python. */
(function () {
    "use strict";

    const BOTTOM_SLACK_PX = 4;
    const container = document.getElementById("transcript");

    const md = window.markdownit({
        html: false,
        linkify: true,
        breaks: false,
        highlight: highlightCode,
    });

    function highlightCode(code, lang) {
        if (lang && window.hljs.getLanguage(lang)) {
            try {
                return (
                    '<pre class="hljs"><code>' +
                    window.hljs.highlight(code, { language: lang, ignoreIllegals: true }).value +
                    "</code></pre>"
                );
            } catch (e) {
                /* fall through to the escaped default below */
            }
        }
        return '<pre class="hljs"><code>' + md.utils.escapeHtml(code) + "</code></pre>";
    }

    // --- LaTeX math: markdown-it-texmath has no browser-ready build on npm,
    // so $$...$$ (display) and $...$ (inline) are pulled out of the raw
    // markdown before rendering (skipping code) and swapped
    // back in as KaTeX HTML afterwards. Placeholders use control characters
    // that cannot occur in real prose and are never markdown-significant, so
    // they survive inline parsing untouched. ---
    const MATH_MARK_START = "MATH";
    const MATH_MARK_END = "";
    const CODE_SPAN_SPLIT_RE = /(`[^`\n]+`)/g;
    const HTML_TAG_SPLIT_RE = /(<[^>]*>)/;
    const DISPLAY_MATH_RE = /\$\$([^$]+?)\$\$/g;
    const INLINE_MATH_RE = /\$([^\s$](?:[^$]*[^\s$])?)\$/g;

    // Code blocks come from markdown-it's own parse rather than a regex: only
    // the parser can tell indented code from an indented list item.
    function codeBlockLines(text) {
        const lines = new Set();
        md.parse(text, {}).forEach(function (token) {
            if ((token.type === "fence" || token.type === "code_block") && token.map) {
                for (let line = token.map[0]; line < token.map[1]; line++) lines.add(line);
            }
        });
        return lines;
    }

    function splitByCodeBlocks(text) {
        const code = codeBlockLines(text);
        const chunks = [];
        text.split("\n").forEach(function (line, i) {
            const isCode = code.has(i);
            const last = chunks[chunks.length - 1];
            if (last && last.isCode === isCode) last.lines.push(line);
            else chunks.push({ isCode: isCode, lines: [line] });
        });
        return chunks;
    }

    function extractMath(text) {
        const blocks = [];
        function stash(display) {
            return function (_match, latex) {
                const id = blocks.length;
                blocks.push({ latex: latex, display: display });
                return MATH_MARK_START + id + MATH_MARK_END;
            };
        }
        function stashOutsideCodeSpans(prose) {
            return prose
                .split(CODE_SPAN_SPLIT_RE)
                .map(function (segment, i) {
                    if (i % 2 === 1) return segment; // a captured code span
                    return segment
                        .replace(DISPLAY_MATH_RE, stash(true))
                        .replace(INLINE_MATH_RE, stash(false));
                })
                .join("");
        }
        const rebuilt = splitByCodeBlocks(text)
            .map(function (chunk) {
                const joined = chunk.lines.join("\n");
                return chunk.isCode ? joined : stashOutsideCodeSpans(joined);
            })
            .join("\n");
        return { text: rebuilt, blocks: blocks };
    }

    // Inside a tag (a link title, an image's alt text) the placeholder can only
    // go back as plain text: KaTeX markup there would end the attribute early.
    function injectMath(html, blocks) {
        const markRe = new RegExp(MATH_MARK_START + "(\\d+)" + MATH_MARK_END, "g");
        return html
            .split(HTML_TAG_SPLIT_RE)
            .map(function (segment, i) {
                const insideTag = i % 2 === 1;
                return segment.replace(markRe, function (_match, idxStr) {
                    const block = blocks[parseInt(idxStr, 10)];
                    if (!block) return "";
                    const delimiter = block.display ? "$$" : "$";
                    return insideTag
                        ? md.utils.escapeHtml(delimiter + block.latex + delimiter)
                        : renderLatex(block);
                });
            })
            .join("");
    }

    function renderLatex(block) {
        try {
            return window.katex.renderToString(block.latex, {
                throwOnError: false,
                displayMode: block.display,
            });
        } catch (e) {
            return md.utils.escapeHtml(block.latex);
        }
    }

    // Python found the same blocks in the same markdown (code_blocks.py). A
    // button names one by its id: it is only drawn next to the very same code.
    const plainFence = md.renderer.rules.fence;
    md.renderer.rules.fence = function (tokens, i, options, env, self) {
        const html = plainFence(tokens, i, options, env, self);
        const code = env.codes[env.nextCode++];
        return code && code.code === tokens[i].content ? codeHtml(code, html) : html;
    };

    function codeHtml(code, html) {
        const run = code.running ? "Stop" : code.ran ? "Run again" : "Run";
        const buttons = (code.runs
            ? '<button class="code-run" title="Run it in the Python session of SciQLop">' + run + "</button>" +
              '<button class="code-notebook" title="Add it to a notebook">To notebook</button>'
            : "") + '<button class="code-copy" title="Copy this code">Copy</button>';
        return '<div class="code" data-code="' + escapeHtml(code.id) + '"><div class="code-bar"><span>' +
            escapeHtml(code.language) + "</span>" + buttons + "</div>" + html + outputHtml(code) + "</div>";
    }

    function outputHtml(code) {
        if (code.running) return '<p class="code-state">Running…</p>';
        if (!code.ran) return "";
        if (!code.output.length) return '<p class="code-state">Done, nothing to show.</p>';
        return '<div class="code-output' + (code.failed ? " failed" : "") + '">' + code.output.map(function (part) {
            return part.type === "image" ? '<img src="' + escapeHtml(part.data_url) + '">'
                                         : "<pre>" + escapeHtml(part.text) + "</pre>";
        }).join("") + "</div>";
    }

    function renderMarkdown(markdown, codes) {
        const extracted = extractMath(markdown);
        return injectMath(md.render(extracted.text, { codes: codes || [], nextCode: 0 }), extracted.blocks);
    }

    function escapeHtml(text) {
        return text.replace(/[&<>"']/g, function (c) {
            return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
        });
    }

    const MARKS = { done: "✓", failed: "✗", running: "●", unknown: "·" };
    const PLAN_MARKS = { completed: "☑", in_progress: "▸", pending: "☐" };

    function stepSummaryHtml(part) {
        let html = '<span class="mark">' + MARKS[part.state] + "</span> " + escapeHtml(part.label);
        if (part.detail) html += ': <span class="detail">' + escapeHtml(part.detail) + "</span>";
        if (part.problem) html += '<span class="problem">' + escapeHtml(part.problem) + "</span>";
        return html;
    }

    function stepBodyHtml(part) {
        let html = "";
        if (part.input) html += '<pre class="step-input">' + escapeHtml(part.input) + "</pre>";
        if (part.result) html += '<pre class="step-result">' + escapeHtml(part.result) + "</pre>";
        return html || '<p class="nothing">No details.</p>';
    }

    function planHtml(part) {
        const items = part.entries.map(function (entry) {
            return '<li class="' + entry.status + '"><span class="mark">' + PLAN_MARKS[entry.status] +
                "</span> " + escapeHtml(entry.text) + "</li>";
        });
        return '<ul class="plan">' + items.join("") + "</ul>";
    }

    function plainPartHtml(part) {
        switch (part.type) {
            case "text":
                return '<div class="text">' + renderMarkdown(part.markdown, part.codes) + "</div>";
            case "image":
                return '<p class="image"><img src="' + part.data_url + '"></p>';
            case "plan":
                return planHtml(part);
            default:
                return "<div></div>";
        }
    }

    // The times and products of an answer (places.py), the names in a question, wherever the text has
    // them: not in a code block, a formula or another link.
    function linkPlaces(el, places) {
        const byText = new Map(places.map(function (place) { return [place.text, place]; }));
        const longestFirst = Array.from(byText.keys()).sort(function (a, b) { return b.length - a.length; });
        const re = new RegExp("(?<![\\w/])(" + longestFirst.map(function (text) {
            return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
        }).join("|") + ")(?!\\w|[.:/]\\w)");
        const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
        const texts = [];
        while (walker.nextNode()) {
            if (!walker.currentNode.parentElement.closest("a, pre, .katex, .code-bar")) texts.push(walker.currentNode);
        }
        texts.forEach(function (node) {
            const pieces = node.data.split(re);
            if (pieces.length === 1) return;
            node.replaceWith.apply(node, pieces.map(function (piece, i) {
                return i % 2 ? placeLink(byText.get(piece)) : document.createTextNode(piece);
            }));
        });
    }

    function placeLink(place) {
        const link = document.createElement(place.href ? "a" : "span");
        link.className = place.href ? "place" : "name";
        if (place.href) link.href = place.href;
        link.title = place.tip;
        link.textContent = place.text;
        return link;
    }

    function createElementFromHtml(html) {
        const wrapper = document.createElement("div");
        wrapper.innerHTML = html;
        return wrapper.firstElementChild;
    }

    // Compared against the html it was built from: innerHTML is the browser's
    // normalised form (<br/> reads back as <br>), never equal.
    function setHtml(el, html) {
        if (el.sourceHtml === html) return;
        el.sourceHtml = html;
        el.innerHTML = html;
    }

    // A thinking, a step or a group of them: one line that opens. Updated in
    // place, never recreated: a click or a selection landing on it while the
    // answer comes would be lost with the element.
    function updateFold(el, part) {
        el.className = part.type + (part.state ? " " + part.state : "");
        const isStep = part.type === "step";
        setHtml(el.querySelector(":scope > summary"), isStep ? stepSummaryHtml(part) : escapeHtml(part.label));
        el.open = part.open;
        let body = el.querySelector(":scope > .body");
        if (!part.open) {
            if (body) body.remove();
            return;
        }
        if (!body) {
            body = document.createElement("div");
            body.className = "body";
            el.appendChild(body);
        }
        if (part.type === "group") updateParts(body, part.parts);
        else setHtml(body, isStep ? stepBodyHtml(part) : escapeHtml(part.text));
    }

    function newFold(part) {
        const el = document.createElement("details");
        el.dataset.id = part.id;
        el.appendChild(document.createElement("summary"));
        return el;
    }

    function updateParts(holder, parts) {
        while (holder.children.length > parts.length) holder.lastElementChild.remove();
        parts.forEach(function (part, i) {
            const existing = holder.children[i];
            let el = existing;
            if (part.id) {
                if (!existing || existing.dataset.id !== part.id) el = newFold(part);
                updateFold(el, part);
            } else {
                const html = plainPartHtml(part);
                const source = html + JSON.stringify(part.places || []);
                if (!existing || existing.sourceHtml !== source) {
                    el = createElementFromHtml(html);
                    if (part.places && part.places.length) linkPlaces(el, part.places);
                    el.sourceHtml = source;
                }
            }
            if (!existing) holder.appendChild(el);
            else if (existing !== el) holder.replaceChild(el, existing);
        });
    }

    function newMessageSection() {
        return createElementFromHtml(
            '<div class="message"><h4 class="role"></h4><div class="parts"></div><div class="ending"></div></div>'
        );
    }

    function changesHtml(changes) {
        if (!changes) return "";
        return '<p class="changes">' + escapeHtml(changes.text) +
            (changes.undo === "possible" ? '<button class="undo" title="Put these plots back as they were">Undo</button>' : "") +
            (changes.undo === "done" ? "<span>Undone" + (changes.except ? ", except this: " + escapeHtml(changes.except) : "") + "</span>" : "") + "</p>";
    }

    function messageIndex(button) {
        return Array.prototype.indexOf.call(container.children, button.closest(".message"));
    }

    function updateMessageSection(section, message) {
        const head = section.children[0];
        section.className = "message message-" + message.role;
        const copies = message.parts.some(function (part) { return part.type === "text"; });
        setHtml(head, escapeHtml(message.label));
        updateParts(section.children[1], message.parts);
        setHtml(section.children[2],
            (message.note ? '<p class="note">' + escapeHtml(message.note) + "</p>" : "") +
            changesHtml(message.changes) +
            (message.retry ? '<button class="retry">Try again</button>' : "") +
            (copies ? '<button class="copy" title="Copy this message">Copy</button>' : ""));
    }

    // --- Scroll policy ---
    // follow the bottom only while the reader is within BOTTOM_SLACK_PX of
    // it, otherwise keep their place across re-renders, and re-apply after
    // layout keeps changing (image decode, font/highlight CSS) so late
    // layout cannot strand the view mid-way.
    let followBottom = true;
    let restoreScrollY = null;
    let programmaticScroll = false;

    function atBottom() {
        const doc = document.documentElement;
        return doc.scrollHeight - window.scrollY - window.innerHeight <= BOTTOM_SLACK_PX;
    }

    function settleScroll() {
        programmaticScroll = true;
        if (followBottom) {
            window.scrollTo(0, document.documentElement.scrollHeight);
        } else if (restoreScrollY !== null) {
            window.scrollTo(0, restoreScrollY);
        }
        requestAnimationFrame(function () {
            programmaticScroll = false;
        });
    }

    window.addEventListener("scroll", function () {
        if (programmaticScroll) return;
        followBottom = atBottom();
        // The reader's own scrolling is the position to keep; the one captured
        // at the last render goes stale as soon as they scroll again.
        restoreScrollY = followBottom ? null : window.scrollY;
    });

    if (window.ResizeObserver) {
        new ResizeObserver(settleScroll).observe(document.body);
    }

    function onLinkClick(link) {
        backend.open_link(link.getAttribute("href") || "");
    }

    function onSummaryClick(summary) {
        const details = summary.parentElement;
        backend.set_open(details.dataset.id, !details.open); // Python answers with the new model
    }

    function sayCopied(button) {
        button.textContent = "Copied";
        setTimeout(function () { button.textContent = "Copy"; }, 1500);
    }

    function onCopyClick(button) {
        backend.copy_message(messageIndex(button));
        sayCopied(button);
    }

    function codeOf(button) {
        return button.closest(".code").dataset.code;
    }

    function onCodeCopyClick(button) {
        backend.copy_code(codeOf(button));
        sayCopied(button);
    }

    const CLICKS = [
        ["a", onLinkClick],
        ["summary", onSummaryClick],
        ["button.copy", onCopyClick],
        ["button.code-copy", onCodeCopyClick],
        ["button.code-run", function (button) { backend.run_code(codeOf(button)); }],
        ["button.code-notebook", function (button) { backend.code_to_notebook(codeOf(button)); }],
        ["button.undo", function (button) { backend.undo(messageIndex(button)); }],
        ["button.retry", function () { backend.try_again(); }],
    ];

    const startersHolder = document.getElementById("starters");

    function renderStarters(starters) {
        setHtml(startersHolder, starters.map(function (text) {
            return '<button class="starter">' + escapeHtml(text) + "</button>";
        }).join(""));
    }

    startersHolder.addEventListener("click", function (event) {
        const button = event.target.closest("button.starter");
        if (button && backend) backend.pick_starter(Array.prototype.indexOf.call(startersHolder.children, button));
    });

    container.addEventListener("click", function (event) {
        const click = CLICKS.find(function (c) { return event.target.closest(c[0]); });
        if (!click) return;
        event.preventDefault();
        if (backend) click[1](event.target.closest(click[0]));
    });

    let backend = null;

    // Replacing the whole container on every tick destroys and recreates
    // every message's DOM, including whatever the reader's mouse is
    // currently pressed on: the click is lost, even though an
    // identical-looking element replaces it. Diffing per message means only the message that actually
    // changed (normally just the one still streaming in) gets rebuilt, so
    // clicks and text selection on every other message stay intact.
    let renderedMessages = [];

    function render(json) {
        const state = JSON.parse(json);
        const model = state.messages;
        renderStarters(state.starters);
        if (!followBottom) restoreScrollY = window.scrollY;

        while (renderedMessages.length > model.length) {
            container.lastElementChild.remove();
            renderedMessages.pop();
        }
        model.forEach(function (message, i) {
            const state = JSON.stringify(message);
            if (renderedMessages[i] === state) return;
            renderedMessages[i] = state;
            let section = container.children[i];
            if (!section) {
                section = newMessageSection();
                container.appendChild(section);
            }
            updateMessageSection(section, message);
        });

        settleScroll();
        setTimeout(settleScroll, 0);
    }

    new QWebChannel(qt.webChannelTransport, function (channel) {
        backend = channel.objects.backend;
        backend.transcript_changed.connect(render);
        backend.current_state().then(render);
    });
})();
