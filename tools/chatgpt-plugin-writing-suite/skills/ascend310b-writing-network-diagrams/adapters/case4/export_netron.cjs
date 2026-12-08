// Capture the actual Netron DOM graph, not a claimed official export API.
const fs = require('fs');
const path = require('path');
const puppeteer = require(path.join(process.cwd(), 'node_modules/puppeteer'));
(async () => {
  const out = path.resolve(process.argv[2] || 'tmp/case4-detector-diagrams');
  fs.mkdirSync(out, {recursive:true});
  const executablePath = process.env.PUPPETEER_EXECUTABLE_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe';
  const browser = await puppeteer.launch({headless:true, executablePath, args:['--no-sandbox']});
  try {
    for (const [family, port, expected] of [['nanodet',8091,'LeakyRelu'], ['picodet',8092,'HardSigmoid']]) {
      const page = await browser.newPage();
      await page.setRequestInterception(true);
      page.on('request',r => /^(http:\/\/127\.0\.0\.1:|data:|blob:)/.test(r.url()) ? r.continue() : r.abort());
      await page.setViewport({width:1600,height:1000});
      await page.goto(`http://127.0.0.1:${port}/`, {waitUntil:'networkidle0'});
      await page.evaluate(() => [...document.querySelectorAll('button')].find(x => x.textContent.trim()==='Accept')?.click());
      await page.waitForFunction(() => document.querySelectorAll('#canvas .node').length > 0, {timeout:90000});
      const data = await page.evaluate(() => {
        const original = document.querySelector('#canvas');
        const svg = original.cloneNode(true);
        const style = document.createElementNS('http://www.w3.org/2000/svg','style');
        style.textContent = [...document.styleSheets].flatMap(s => {try{return [...s.cssRules].map(r=>r.cssText);}catch{return [];}}).join('\n');
        svg.prepend(style);
        return {svg:svg.outerHTML,text:original.textContent,renderedElements:original.querySelectorAll('.node').length};
      });
      if (!data.text.includes(expected)) throw new Error(`${family}: wrong Netron model context`);
      fs.writeFileSync(path.join(out,`${family}-netron.svg`),data.svg);
      await page.screenshot({path:path.join(out,`${family}-netron.png`)});
      console.log(family, data.renderedElements, 'rendered DOM elements (not ONNX operator count)');
      await page.close();
    }
  } finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exitCode=1;});
