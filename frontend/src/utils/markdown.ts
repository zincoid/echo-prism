import DOMPurify from "dompurify";
import { marked } from "marked";

const CITATION_REGEX = /\[([SMCR]\d+)\]/g;

function injectCitationBadges(html: string): string {
  return html.replace(
    CITATION_REGEX,
    (_match, eid: string) =>
      `<button type="button" data-evidence-id="${eid}" class="inline-flex items-center px-1.5 py-0.5 mx-0.5 rounded-md text-[11px] font-mono font-semibold bg-indigo-50 text-indigo-700 border border-indigo-200/80 hover:bg-indigo-100 hover:border-indigo-300 transition align-baseline cursor-pointer leading-none">${eid}</button>`
  );
}

export function renderGroundedMarkdown(rawText: string): string {
  const html = marked.parseInline(rawText, { async: false }) as string;
  return DOMPurify.sanitize(injectCitationBadges(html), {
    ADD_TAGS: ["button"],
    ADD_ATTR: ["data-evidence-id", "type", "class"],
  });
}

export function renderGroundedBlockMarkdown(rawText: string): string {
  const html = (marked.parse(rawText, { async: false, breaks: true }) as string)
    .replace(
      /<table>/g,
      '<div class="overflow-x-auto my-2 rounded-lg border border-slate-200/80 bg-white"><table>'
    )
    .replace(/<\/table>/g, "</table></div>");
  return DOMPurify.sanitize(injectCitationBadges(html), {
    ALLOWED_TAGS: [
      "p",
      "br",
      "strong",
      "em",
      "code",
      "pre",
      "ul",
      "ol",
      "li",
      "blockquote",
      "h1",
      "h2",
      "h3",
      "h4",
      "hr",
      "table",
      "thead",
      "tbody",
      "tr",
      "th",
      "td",
      "div",
      "button",
    ],
    ADD_ATTR: ["data-evidence-id", "type", "class"],
  });
}

export function sanitizePlainText(rawText: string): string {
  return DOMPurify.sanitize(rawText, { ALLOWED_TAGS: [] });
}
