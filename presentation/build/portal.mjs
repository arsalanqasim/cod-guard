// Run from frontend/portal. Keep the presentation build isolated from the merchant app.
import {createRequire} from 'node:module'
import {pathToFileURL} from 'node:url'
const local=createRequire(process.cwd()+'/package.json')
const {build}=await import(pathToFileURL(local.resolve('vite/package.json').replace('package.json','dist/node/index.js')))
await build({plugins:[{
  name:'tour-only',enforce:'pre',
  transform(code,id){
    if(!id.endsWith('/Finance.tsx'))return
    return code.replace("['Monthly software fee', 3000]", "['Other fixed costs', 0]")
      .replace('costFields.map(([key, label])','costFields.filter(([key])=>key!=="subscription").map(([key, label])')
      .replace(/<div className="fin-tier-list">[\s\S]*?<\/div>/,'')
  }
}],build:{outDir:'../../.venv/walkthrough-ui',emptyOutDir:true}})
