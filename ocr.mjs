// OCR 子进程。
//   node ocr.mjs <image> [langs]
//
// 输出一行 JSON：
//   {"text": "整段文本", "conf": 85.3, "lines": [{text, conf, x0, y0, x1, y1}]}
//
// 为什么单独起进程而不是在主程序里 import：tesseract.js 首次加载模型要 1 秒左右，
// 常驻会白占内存（实测峰值 400 MB）；一次性进程跑完就退，平时占用为 0。

import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createWorker } from 'tesseract.js';

const BASE = path.dirname(fileURLToPath(import.meta.url));
const img = process.argv[2];
const langs = process.argv[3] || 'chi_sim+eng';
// 模型缺失或网络卡住时别让父进程一直等；Python 那边的 300s 超时兜底更粗
const TIMEOUT = Number(process.env.SNIP_OCR_TIMEOUT || 120) * 1000;

if (!img) {
  console.error('usage: node ocr.mjs <image> [langs]');
  process.exit(2);
}

function fail(message) {
  console.error(message);
  process.exit(1);
}

// 先检查模型文件。缺文件时 tesseract.js 会尝试联网下载，失败信息很难懂，
// 而且有些版本会一直重试，看起来像卡死。
for (const lang of langs.split('+')) {
  const model = path.join(BASE, 'tessdata', lang + '.traineddata.gz');
  if (!fs.existsSync(model))
    fail('缺少 OCR 模型：' + model + '\n先运行 install.sh，或执行 npm run models 下载。');
}

const watchdog = setTimeout(() => fail('OCR 超时（' + TIMEOUT / 1000 + ' 秒）'), TIMEOUT);

// 第二个参数 1 = OEM.LSTM_ONLY，只用 LSTM 引擎，比默认快也更准。
// cacheMethod: 'readOnly' 让 tesseract.js 每次都从 .gz 解压到内存、不写回磁盘，
// 否则首次识别会把 traineddata 解压落盘，tessdata 目录立刻从 30 MB 涨到 95 MB。
let worker;
try {
  worker = await createWorker(langs, 1, {
    langPath: path.join(BASE, 'tessdata'),
    cachePath: path.join(BASE, 'tessdata'),
    cacheMethod: 'readOnly',
    gzip: true,
    errorHandler: (e) => console.error('worker:', e && e.message ? e.message : e),
  });
} catch (e) {
  clearTimeout(watchdog);
  fail('OCR 初始化失败：' + (e && e.message ? e.message : e));
}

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
} catch (e) {
  fail('OCR 失败：' + (e && e.message ? e.message : e));
} finally {
  clearTimeout(watchdog);
  // 不等这个 worker 回收就退，node 进程会挂着不退
  await worker.terminate();
}
