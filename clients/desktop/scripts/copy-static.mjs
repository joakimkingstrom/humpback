// The connect screen's page, script, style and the mark go beside its compiled script (dist/connect/).
import { cpSync } from 'node:fs'

cpSync('src/connect/index.html', 'dist/connect/index.html')
cpSync('src/connect/style.css', 'dist/connect/style.css')
cpSync('src/connect/connect.js', 'dist/connect/connect.js')
cpSync('build/tray.png', 'dist/connect/mark.png')
