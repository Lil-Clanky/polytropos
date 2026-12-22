// --- p2-achievements: a badge's share card, 1200 by 630 pixels like the cards of Hermes's own Achievements page, the
// size social sites show whole. It is drawn on a canvas in this page's own colours and stays in the browser: Download
// PNG saves it and Copy image puts it on the clipboard. Nothing is sent anywhere.

const AchCard = { w: 1200, h: 630 };
const AchInks = ["card", "text", "muted", "line", "tier", "label"];  // the page's colours the card takes (67-ach-share.css)

/** `text` in lines of at most `width` pixels in the canvas's font, `most` of them at most; a cut ends in an ellipsis. */
function AchLines(g, text, width, most) {
  const lines = [];
  String(text || "").split(/\s+/).filter(Boolean).forEach(function (word) {
    const last = lines.length - 1;
    if (last >= 0 && g.measureText(lines[last] + " " + word).width <= width) lines[last] += " " + word;
    else lines.push(word);
  });
  if (lines.length > most) {
    lines.length = most;
    lines[most - 1] += "…";
  }
  return lines;
}

/** The card of badge `a` at level `lv`, drawn in `ink` (the page's colours and fonts), laid out as Hermes lays out
    its own: the icon on the left, the words on the right. Null when this browser cannot draw it. */
function AchDraw(a, lv, ink) {
  const canvas = document.createElement ? document.createElement("canvas") : null;
  const g = canvas && canvas.getContext ? canvas.getContext("2d") : null;
  if (!g || typeof window.Path2D !== "function") return null;
  const W = AchCard.w, H = AchCard.h, x = 520, width = W - x - 70;
  canvas.width = W;
  canvas.height = H;
  g.fillStyle = ink.card;
  g.fillRect(0, 0, W, H);
  g.strokeStyle = ink.line;
  g.lineWidth = 2;
  g.strokeRect(1, 1, W - 2, H - 2);
  g.fillStyle = ink.tier;
  g.fillRect(0, 0, W, 8);
  // the medal: the badge's icon in a ring of its tier's colour
  g.strokeStyle = ink.tier;
  g.lineWidth = 8;
  g.beginPath();
  g.arc(280, 315, 180, 0, 2 * Math.PI);
  g.stroke();
  g.save();
  g.translate(172, 207);
  g.scale(9, 9);  // Lucide's 24-pixel icon, 216 pixels wide
  g.lineWidth = 1.75;
  g.lineCap = "round";
  g.lineJoin = "round";
  g.stroke(new window.Path2D(AchIcons[a.icon] || AchIcons.trophy));
  g.restore();
  // the words
  g.textBaseline = "top";
  g.fillStyle = ink.muted;
  g.font = "600 22px " + ink.mono;
  g.fillText(String(a.category || "").toUpperCase(), x, 112);
  g.fillStyle = ink.text;
  g.font = "700 64px " + ink.display;
  let y = 150;
  AchLines(g, a.name, width, 2).forEach(function (line) { g.fillText(line, x, y); y += 74; });
  g.fillStyle = ink.label;
  g.font = "700 30px " + ink.display;
  g.fillText(a.tier + (typeof a.value === "number" ? ": " + AchHow(a.value, a.one, a.unit) : ""), x, y + 10);
  y += 66;
  g.fillStyle = ink.text;
  g.font = "400 26px " + ink.display;
  AchLines(g, a.description, width, 3).forEach(function (line) { g.fillText(line, x, y); y += 34; });
  g.fillStyle = ink.muted;
  g.font = "600 20px " + ink.mono;
  g.textBaseline = "bottom";
  g.fillText("POLYTROPOS FOR HERMES AGENT", 70, H - 40);
  g.textAlign = "right";
  g.fillText(("Level " + AchNum(lv.level) + ", " + lv.rank).toUpperCase(), W - 70, H - 40);
  return canvas;
}

/** The card itself: the page's colours read from probes in the tier's class, the card drawn once per change, and the
    ways to keep it. */
function AchShareCard(props) {
  const a = props.a, lv = props.level || {};
  const probes = useRef({}), link = useRef(null);
  const [card, setCard] = useState(null);  // { canvas, url }, or { failed: true }
  const [copied, setCopied] = useState(null);  // null, "yes" or "no"
  useEffect(function () {
    const look = window.getComputedStyle, ink = {};
    AchInks.forEach(function (k) {
      const style = look && probes.current[k] ? look(probes.current[k]) : null;
      ink[k] = style && style.color;
      if (k === "text") ink.display = (style && style.fontFamily) || "sans-serif";
      if (k === "muted") ink.mono = (style && style.fontFamily) || "monospace";
    });
    let canvas = null, url = null;
    try {
      canvas = AchInks.every(function (k) { return ink[k]; }) ? AchDraw(a, lv, ink) : null;
      url = canvas ? canvas.toDataURL("image/png") : null;
    } catch (e) {
      url = null;  // a canvas the browser will not export
    }
    setCard(url ? { canvas: canvas, url: url } : { failed: true });
    setCopied(null);
  }, [a.id, a.tier, a.value, lv.level]);
  const canCopy = !!(navigator.clipboard && navigator.clipboard.write && window.ClipboardItem && window.isSecureContext);
  function copy() {
    const blob = new Promise(function (resolve, reject) {
      card.canvas.toBlob(function (b) { if (b) resolve(b); else reject(new Error("no image")); }, "image/png");
    });
    navigator.clipboard.write([new window.ClipboardItem({ "image/png": blob })])
      .then(function () { setCopied("yes"); }, function () { setCopied("no"); });
  }
  const file = "polytropos-" + a.id + "-" + String(a.tier).toLowerCase() + ".png";
  const said = "Share card: " + a.name + ", " + a.tier + (typeof a.value === "number" ? ", " + AchHow(a.value, a.one, a.unit) : "") +
    ". Level " + AchNum(lv.level) + ", " + lv.rank + ".";
  return h("div", { className: "poly-ach-share-body" },
    h("span", { className: "poly-ach-inks " + AchTierClass(a.tier), "aria-hidden": "true" }, AchInks.map(function (k) {
      return h("span", { key: k, className: "poly-ach-ink-" + k, ref: function (el) { probes.current[k] = el; } });
    })),
    !card ? h(Skeleton, { lines: 3, label: "Drawing the card" })
      : card.failed ? h(Problem, { text: "This browser could not draw the card." })
      : h(React.Fragment, null,
        h("img", { className: "poly-ach-share-card", src: card.url, alt: said, width: AchCard.w, height: AchCard.h }),
        h("div", { className: "poly-save-row" },
          h(Button, { variant: "primary", onClick: function () { if (link.current && link.current.click) link.current.click(); } }, "Download PNG"),
          canCopy ? h(Button, { onClick: copy }, copied === "yes" ? "Copied" : "Copy image") : null,
          h("a", { ref: link, href: card.url, download: file, hidden: true, tabIndex: -1 }, file)),
        h("span", { className: "poly-sr", "aria-live": "polite" },
          copied === "yes" ? "Copied." : copied === "no" ? "Could not copy the image. Download it instead." : "")));
}

/** A badge's share card in Hermes's dialog, else in a panel at the top of the view. `onClose` closes it. */
function AchShare(props) {
  const a = props.a, title = "Share " + a.name + ", " + a.tier;
  const lead = "An image of " + AchNum(AchCard.w) + " by " + AchNum(AchCard.h) + " pixels, the size social sites show whole. " +
    "It stays in this browser until you save or copy it.";
  const heading = useRef(null);
  useEffect(function () { if (heading.current && heading.current.focus) heading.current.focus(); }, []);
  const body = h(AchShareCard, { a: a, level: props.level });
  if (C.Dialog && C.DialogContent) {
    return h(C.Dialog, { open: true, onOpenChange: function (open) { if (!open) props.onClose(); } },
      h(C.DialogContent, { className: "poly poly-ach-share" },
        h(C.DialogHeader || "div", null, h(C.DialogTitle || "h2", null, title), h(C.DialogDescription || "p", null, lead)),
        body,
        h(C.DialogFooter || "div", null, h(Button, { variant: "ghost", onClick: props.onClose }, "Close"))));
  }
  return h("section", { className: "poly-ach-share poly-ach-share-panel", "aria-labelledby": "poly-ach-share-title",
    onKeyDown: function (e) { if (e.key === "Escape") { e.preventDefault(); props.onClose(); } } },
    h("h2", { id: "poly-ach-share-title", className: "poly-ach-share-title", ref: heading, tabIndex: -1 }, title),
    h("p", { className: "poly-muted" }, lead),
    body,
    h("div", { className: "poly-save-row" }, h(Button, { variant: "ghost", onClick: props.onClose }, "Close")));
}
