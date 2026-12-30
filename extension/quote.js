/**
 * Shared by the popup and the content script: quotes the page text behind a result.
 */

/**
 * Shorten a clause around its evidence and split it into plain and matched parts.
 * @param {{text?: string, evidence?: string[]}} pattern - An entry of top_patterns.
 * @returns {{text: string, match: boolean}[]} Parts in order. Empty without clause text.
 */
function quoteParts({ text = "", evidence = [] }) {
  if (!text) return [];
  const QUOTE_MAX_CHARS = 180;
  const first = evidence.length ? Math.max(0, text.indexOf(evidence[0])) : 0;
  const start = text.length <= QUOTE_MAX_CHARS ? 0 : Math.max(0, Math.min(first - 40, text.length - QUOTE_MAX_CHARS));
  const excerpt = text.slice(start, start + QUOTE_MAX_CHARS);

  const parts = [];
  const add = (value, match) => value && parts.push({ text: value, match });
  add(start > 0 ? "…" : "", false);
  let position = 0;
  for (const phrase of evidence) {
    const at = excerpt.indexOf(phrase, position);
    if (!phrase || at < 0) continue;
    add(excerpt.slice(position, at), false);
    add(phrase, true);
    position = at + phrase.length;
  }
  add(excerpt.slice(position), false);
  add(start + QUOTE_MAX_CHARS < text.length ? "…" : "", false);
  return parts;
}

/**
 * Paragraph that quotes the page, with the matched words in bold. Built from
 * text nodes, because the text comes from web pages.
 * @param {object} pattern - An entry of top_patterns.
 * @param {string} className - Class of the paragraph.
 * @returns {HTMLParagraphElement|null} Null without clause text.
 */
function quoteElement(pattern, className) {
  const parts = quoteParts(pattern);
  if (!parts.length) return null;
  const el = document.createElement("p");
  el.className = className;
  el.append("Found on this page: “");
  for (const part of parts) {
    if (!part.match) {
      el.append(part.text);
      continue;
    }
    const strong = document.createElement("strong");
    strong.textContent = part.text;
    el.append(strong);
  }
  const more = (pattern.occurrences || 1) - 1;
  el.append(more > 0 ? `” and ${more} more like it` : "”");
  return el;
}
