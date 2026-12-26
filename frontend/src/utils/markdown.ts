import DOMPurify from "dompurify";
import { marked } from "marked";

const CITATION_REGEX = /\[([SMCR]\d+)\]/g;

export function renderGroundedMarkdown(rawText: string): string {
  const html = marked.parseInline(rawText, { async: false }) as string;
  const withBadges = html.replace(
    CITATION_REGEX,
    (_match, eid: string) =>
      `<button type="button" data-evidence-id="${eid}" class="inline-flex items-center px-1.5 py-0.5 mx-0.5 rounded text-xs font-mono font-semibold bg-sky-500/15 text-sky-300 border border-sky-500/30 hover:bg-sky-500/30 transition cursor-pointer">[${eid}]</button>`
  );

  return DOMPurify.sanitize(withBadges, {
    ADD_TAGS: ["button"],
    ADD_ATTR: ["data-evidence-id", "type", "class"],
  });
}

export function sanitizePlainText(rawText: string): string {
  return DOMPurify.sanitize(rawText, { ALLOWED_TAGS: [] });
}
