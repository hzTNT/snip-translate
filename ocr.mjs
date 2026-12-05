// OCR 子进程。
//   node ocr.mjs <image> [langs]
//
// 输出一行 JSON：
//   {"text": "整段文本", "conf": 85.3, "lines": [{text, conf, x0, y0, x1, y1}]}
//
// 为什么单独起进程而不是在主程序里 import：tesseract.js 首次加载模型要 1 秒左右，
// 常驻会白占内存（实测峰值 400 MB）；一次性进程跑完就退，平时占用为 0。

import { createWorker } from 'tesseract.js';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const BASE = path.dirname(fileURLToPath(import.meta.url));
const img = process.argv[2];
const langs = process.argv[3] || 'chi_sim+eng';

if (!img) {
  console.error('usage: node ocr.mjs <image> [langs]');
  process.exit(2);
}

// 第二个参数 1 = OEM.LSTM_ONLY，只用 LSTM 引擎，比默认快也更准。
// cacheMethod: 'readOnly' 让 tesseract.js 每次都从 .gz 解压到内存、不写回磁盘，
// 否则首次识别会把 traineddata 解压落盘，tessdata 目录立刻从 30 MB 涨到 95 MB。
const worker = await createWorker(langs, 1, {
  langPath: path.join(BASE, 'tessdata'),
  cachePath: path.join(BASE, 'tessdata'),
  cacheMethod: 'readOnly',
  gzip: true,
  errorHandler: (e) => console.error('worker:', e && e.message ? e.message : e),
});

try {
  // blocks: true 才拿得到行级 bbox，译文要按行贴合原文位置，没有这个就只能整段翻。
  const { data } = await worker.recognize(img, {}, { text: true, blocks: true });

  const lines = [];
  for (const block of data.blocks || []) {
    for (const par of block.paragraphs || []) {
      for (const line of par.lines || []) {
        const t = (line.text || '').trim();
        if (!t) continue;
        const b = line.bbox || {};
        lines.push({
          text: t,
          conf: line.confidence || 0,
          x0: b.x0 || 0, y0: b.y0 || 0, x1: b.x1 || 0, y1: b.y1 || 0,
        });
      }
    }
  }

  // 只打 JSON，不带任何别的输出——主程序直接 json.loads(stdout)
  process.stdout.write(JSON.stringify({
    text: data.text || '',
    conf: data.confidence || 0,
    lines,
  }));
} finally {
  // 不等这个 worker 回收就退，node 进程会挂着不退
  await worker.terminate();
}
