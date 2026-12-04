#!/usr/bin/env node
// Wraps site/index.html (authored as a body fragment) into a full document in
// docs/ for GitHub Pages, and copies its assets.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const src = fs.readFileSync(path.join(ROOT, 'site', 'index.html'), 'utf8');
const out = path.join(ROOT, 'docs');
fs.mkdirSync(path.join(out, 'assets'), { recursive: true });
const html = `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta property="og:title" content="RVC Voicechanger">
<meta property="og:description" content="Real-time AI voice changer for macOS and Windows. Free and open source.">
<meta property="og:image" content="https://jaydev-27.github.io/RVC-Voicechanger/assets/og.png">
</head>
<body>
${src}
</body>
</html>
`;
fs.writeFileSync(path.join(out, 'index.html'), html);
fs.cpSync(path.join(ROOT, 'site', 'assets'), path.join(out, 'assets'), { recursive: true });
fs.writeFileSync(path.join(out, '.nojekyll'), '');
console.log('docs/ updated');
