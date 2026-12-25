from playwright.sync_api import sync_playwright
from pathlib import Path
with sync_playwright() as p:
 b=p.chromium.launch(args=['--no-sandbox'])
 html=(Path(__file__).resolve().parents[1] / 'index.html').read_text()
 for width in (390,1280):
  page=b.new_page(viewport={'width':width,'height':850})
  errors=[]
  page.on('pageerror',lambda e:errors.append(str(e)))
  page.set_content(html.replace('/*SESSION*/null','{job:"abc",files:["a","b"],submit:"send",status:"s",result:"movie"}'))
  page.evaluate("window.fetch=async()=>({ok:true,json:async()=>'Ready'})")
  page.set_input_files('#clips',[dict(name=n,mimeType="video/mp4",buffer=b'video') for n in ('one.mp4','two.mp4')])
  page.locator('#list button').nth(2).click()
  assert page.locator('#list button').first.inner_text().endswith('two.mp4')
  assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
  page.locator('#render').click()
  page.wait_for_selector('a',timeout=8000)
  print(width,page.locator('output').inner_text(),errors)
  assert not errors
 b.close()
