import React from 'react';
import { ArrowUpRight } from 'lucide-react';

interface MarkdownMessageProps {
  content: string;
  onCitationClick?: (itemId: string) => void;
}

const TOKEN_REGEX = /(\*\*.*?\*\*|`[^`]+`|CVE-\d{4}-\d{4,7}|\bT\d{4}(?:\.\d{3})?\b)/g;

function renderInlineTokens(
  text: string,
  onCitationClick?: (itemId: string) => void,
  keyPrefix = 'tok'
): React.ReactNode[] {
  const parts = text.split(TOKEN_REGEX);
  return parts.map((part, idx) => {
    const key = `${keyPrefix}-${idx}`;
    if (!part) return null;

    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      const inner = part.slice(2, -2);
      return (
        <strong key={key} className="font-semibold text-light-on-surface dark:text-dark-on-surface">
          {renderInlineTokens(inner, onCitationClick, `${key}-b`)}
        </strong>
      );
    }

    if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
      return (
        <code
          key={key}
          className="px-1.5 py-0.5 rounded-sm bg-light-surface-container-highest dark:bg-dark-surface-container-highest font-mono text-label-sm text-light-primary dark:text-dark-primary"
        >
          {part.slice(1, -1)}
        </code>
      );
    }

    if (/^CVE-\d{4}-\d{4,7}$/.test(part)) {
      return (
        <button
          key={key}
          type="button"
          onClick={() => onCitationClick?.(part)}
          title={`Ver explicación de ${part} en CVE and ATT&CK`}
          className="inline-flex items-center gap-1 px-1.5 py-0.5 mx-0.5 rounded-sm bg-light-primary/15 dark:bg-dark-primary/15 border border-light-primary/60 dark:border-dark-primary/60 font-mono text-label-sm text-light-primary dark:text-dark-primary hover:bg-light-primary dark:hover:bg-dark-primary hover:text-light-on-primary dark:hover:text-dark-on-primary transition-colors cursor-pointer align-baseline"
        >
          <span>{part}</span>
          <ArrowUpRight className="w-3 h-3 shrink-0" aria-hidden="true" />
        </button>
      );
    }

    if (/^T\d{4}(?:\.\d{3})?$/.test(part)) {
      return (
        <button
          key={key}
          type="button"
          onClick={() => onCitationClick?.(part)}
          title={`Ver técnica ${part} en CVE and ATT&CK`}
          className="inline-flex items-center gap-1 px-1.5 py-0.5 mx-0.5 rounded-sm bg-light-tertiary/15 dark:bg-dark-tertiary/15 border border-light-tertiary/60 dark:border-dark-tertiary/60 font-mono text-label-sm text-light-tertiary dark:text-dark-tertiary hover:bg-light-tertiary dark:hover:bg-dark-tertiary hover:text-light-on-tertiary dark:hover:text-dark-on-tertiary transition-colors cursor-pointer align-baseline"
        >
          <span>{part}</span>
          <ArrowUpRight className="w-3 h-3 shrink-0" aria-hidden="true" />
        </button>
      );
    }

    return <React.Fragment key={key}>{part}</React.Fragment>;
  });
}

export function MarkdownMessage({ content, onCitationClick }: MarkdownMessageProps) {
  const blocks = content.split(/(```[\s\S]*?```)/g);

  return (
    <div className="flex flex-col gap-gutter-xs font-body text-body-md text-light-on-surface dark:text-dark-on-surface leading-relaxed max-w-prose">
      {blocks.map((block, bIdx) => {
        if (block.startsWith('```') && block.endsWith('```')) {
          const inner = block.slice(3, -3);
          const firstNewline = inner.indexOf('\n');
          const code = firstNewline !== -1 ? inner.slice(firstNewline + 1).trim() : inner.trim();
          return (
            <pre
              key={`pre-${bIdx}`}
              className="my-gutter-xs p-gutter-md rounded-sm bg-light-surface-container-lowest dark:bg-dark-surface-container-lowest border border-light-outline-variant dark:border-dark-outline-variant font-mono text-mono-md text-light-on-surface dark:text-dark-on-surface overflow-x-auto"
            >
              <code>{code}</code>
            </pre>
          );
        }

        const lines = block.split('\n');
        const elements: React.ReactNode[] = [];
        let listItems: React.ReactNode[] = [];

        const flushList = (keySuffix: string) => {
          if (listItems.length > 0) {
            elements.push(
              <ul key={`ul-${bIdx}-${keySuffix}`} className="flex flex-col gap-gutter-xs my-gutter-xs">
                {listItems}
              </ul>
            );
            listItems = [];
          }
        };

        lines.forEach((line, lIdx) => {
          const trimmed = line.trim();
          if (trimmed.startsWith('### ')) {
            flushList(`h3-${lIdx}`);
            elements.push(
              <h3
                key={`h3-${bIdx}-${lIdx}`}
                className="font-headline text-title-lg text-light-on-surface dark:text-dark-on-surface mt-gutter-xs mb-gutter-xs"
              >
                {renderInlineTokens(trimmed.slice(4), onCitationClick, `h3-${bIdx}-${lIdx}`)}
              </h3>
            );
          } else if (trimmed.startsWith('## ')) {
            flushList(`h2-${lIdx}`);
            elements.push(
              <h2
                key={`h2-${bIdx}-${lIdx}`}
                className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface mt-gutter-xs mb-gutter-xs"
              >
                {renderInlineTokens(trimmed.slice(3), onCitationClick, `h2-${bIdx}-${lIdx}`)}
              </h2>
            );
          } else if (trimmed.startsWith('- ') || trimmed.startsWith('* ')) {
            listItems.push(
              <li key={`li-${bIdx}-${lIdx}`} className="ml-4 list-disc text-body-md">
                {renderInlineTokens(trimmed.slice(2), onCitationClick, `li-${bIdx}-${lIdx}`)}
              </li>
            );
          } else if (trimmed === '') {
            flushList(`br-${lIdx}`);
          } else {
            flushList(`p-${lIdx}`);
            elements.push(
              <p key={`p-${bIdx}-${lIdx}`} className="text-body-md">
                {renderInlineTokens(line, onCitationClick, `p-${bIdx}-${lIdx}`)}
              </p>
            );
          }
        });

        flushList('end');
        return <React.Fragment key={`blk-${bIdx}`}>{elements}</React.Fragment>;
      })}
    </div>
  );
}
