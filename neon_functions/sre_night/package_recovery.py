"""Build a self-contained Node 24 Neon upload in a temporary directory."""
from pathlib import Path
import subprocess, sys, tempfile, zipfile
src=Path(__file__).resolve().parent

def build(destination):
    with tempfile.TemporaryDirectory() as folder:
        d=Path(folder)
        for source,name in [('recovery-package.json','package.json'),('recovery-lock.json','package-lock.json')]:
            (d/name).write_bytes((src/source).read_bytes())
        subprocess.run(['npm','ci','--ignore-scripts','--no-audit','--no-fund'],cwd=d,check=True)
        (d/'driver.mjs').write_text('import pg from "pg";export const Client=pg.Client;')
        subprocess.run(['node_modules/.bin/esbuild','driver.mjs','--bundle','--minify','--platform=node',
            '--format=esm','--target=node24','--external:pg-native','--outfile=pg.mjs',
            '--banner:js=import {createRequire} from "node:module";const require=createRequire(import.meta.url);'],cwd=d,check=True)
        with zipfile.ZipFile(destination,'x',zipfile.ZIP_DEFLATED) as out:
            out.writestr('index.mjs',"export {default} from './sre_night/recovery.mjs';")
            out.writestr('package.json','{"private":true,"type":"module"}')
            out.write(d/'pg.mjs','sre_night/pg.mjs')
            for name in ('index.mjs','backup.mjs','recovery.mjs'):
                out.writestr('sre_night/'+name,(src/name).read_text().replace('import("pg")','import("./pg.mjs")'))
        with tempfile.TemporaryDirectory() as clean:
            with zipfile.ZipFile(destination) as z:z.extractall(clean)
            subprocess.run(['node','--input-type=module','-e',
                'import h from "./index.mjs";import {Client} from "./sre_night/pg.mjs";if(typeof h.fetch!=="function"||typeof Client!=="function")process.exit(1)'],cwd=clean,check=True)

if __name__=='__main__':build(sys.argv[1])
