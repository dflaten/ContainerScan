import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, test } from 'vitest';

const appCss = readFileSync(resolve(process.cwd(), 'src/app.css'), 'utf8');

function findMatchingBrace(source, openIndex) {
  let depth = 0;

  for (let index = openIndex; index < source.length; index += 1) {
    if (source[index] === '{') {
      depth += 1;
    } else if (source[index] === '}') {
      depth -= 1;

      if (depth === 0) {
        return index;
      }
    }
  }

  throw new Error('Could not find matching closing brace in app.css');
}

function extractAtRuleBody(css, atRule) {
  const start = css.indexOf(atRule);

  if (start === -1) {
    throw new Error(`Could not find ${atRule} in app.css`);
  }

  const openIndex = css.indexOf('{', start);
  const closeIndex = findMatchingBrace(css, openIndex);

  return css.slice(openIndex + 1, closeIndex);
}

function parseDeclarations(body) {
  const declarations = {};

  for (const part of body.split(';')) {
    const trimmed = part.trim();

    if (!trimmed) {
      continue;
    }

    const colonIndex = trimmed.indexOf(':');
    const property = trimmed.slice(0, colonIndex).trim().toLowerCase();
    const value = trimmed.slice(colonIndex + 1).trim().replace(/\s+/g, ' ');

    declarations[property] = value;
  }

  return declarations;
}

function parseRules(css) {
  const rules = [];
  let cursor = 0;

  while (cursor < css.length) {
    while (cursor < css.length && /\s/.test(css[cursor])) {
      cursor += 1;
    }

    if (cursor >= css.length) {
      break;
    }

    const openIndex = css.indexOf('{', cursor);

    if (openIndex === -1) {
      break;
    }

    const selector = css.slice(cursor, openIndex).replace(/\s+/g, ' ').trim();
    const closeIndex = findMatchingBrace(css, openIndex);
    const body = css
      .slice(openIndex + 1, closeIndex)
      .replace(/\/\*[\s\S]*?\*\//g, '')
      .trim();

    rules.push({ selector, declarations: parseDeclarations(body) });
    cursor = closeIndex + 1;
  }

  return rules;
}

const printRules = parseRules(extractAtRuleBody(appCss, '@media print'));

function selectorsForRule(rule) {
  return rule.selector.split(',').map((selector) => selector.trim());
}

function printRule(selector) {
  const matchingRules = printRules.filter((rule) =>
    selectorsForRule(rule).includes(selector)
  );

  if (matchingRules.length === 0) {
    throw new Error(`No ${selector} rule found inside @media print`);
  }

  return Object.assign({}, ...matchingRules.map((rule) => rule.declarations));
}

describe('print layout styles', () => {
  test('keeps the letter portrait page and fixed two-column sheet layout', () => {
    expect(printRule('@page')).toMatchObject({
      size: 'letter portrait',
      margin: '0.25in'
    });

    expect(printRule('.print-sheet')).toMatchObject({
      'column-gap': '0.5in',
      'row-gap': '0.55in',
      'grid-template-columns': 'repeat(2, 3in)',
      'grid-auto-rows': '3in',
      width: '7.25in',
      'align-content': 'start',
      padding: '0.1in 0',
      margin: '0 auto'
    });

    expect(printRule('.print-sheet-pages')).toMatchObject({ gap: '0' });
    expect(printRule('.print-page')).toMatchObject({
      width: '8in',
      gap: '0'
    });
  });

  test('keeps the original fixed-size label tile and QR dimensions', () => {
    expect(printRule('.print-tile')).toMatchObject({
      'box-sizing': 'content-box',
      width: '3in',
      height: '3in',
      'aspect-ratio': 'auto',
      gap: '0.18in',
      padding: '0.24in 0.2in',
      'box-shadow': 'none',
      'page-break-inside': 'avoid'
    });

    expect(printRule('.print-tile-code')).toMatchObject({
      'font-size': '0.34in'
    });

    expect(printRule('.print-tile-qr')).toMatchObject({
      'box-sizing': 'content-box',
      'justify-self': 'stretch',
      width: 'auto',
      'min-width': 'auto',
      padding: '0.14in'
    });

    expect(printRule('.print-tile-qr img')).toMatchObject({
      width: '1.82in',
      'max-width': '100%'
    });
  });

  test('strips app chrome from printed output', () => {
    expect(printRule('.print-sheet-panel')).toMatchObject({
      border: '0',
      'box-shadow': 'none',
      padding: '0',
      margin: '0',
      'backdrop-filter': 'none',
      'border-radius': '0'
    });

    const hiddenRule = printRules.find((rule) =>
      selectorsForRule(rule).includes('.print-toolbar')
    );

    expect(hiddenRule).toBeDefined();
    expect(hiddenRule.declarations.display).toBe('none !important');

    const hiddenSelectors = selectorsForRule(hiddenRule);

    for (const selector of [
      '.site-header',
      '.print-toolbar',
      '.panel:not(.print-sheet-panel)',
      '.print-page-meta',
      '.print-preview-actions'
    ]) {
      expect(hiddenSelectors).toContain(selector);
    }
  });
});
