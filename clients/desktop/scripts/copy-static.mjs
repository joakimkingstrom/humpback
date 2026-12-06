// The app's own pages (the connect screen, the settings window): their page, script and style, and
// the connect screen's mark, go beside the compiled scripts (dist/connect/, dist/settings-screen/).
import { cpSync } from 'node:fs'

cpSync('src/connect/index.html', 'dist/connect/index.html')
cpSync('src/connect/style.css', 'dist/connect/style.css')
cpSync('src/connect/connect.js', 'dist/connect/connect.js')
cpSync('build/tray.png', 'dist/connect/mark.png')
cpSync('src/settings-screen/index.html', 'dist/settings-screen/index.html')
cpSync('src/settings-screen/style.css', 'dist/settings-screen/style.css')
cpSync('src/settings-screen/settings.js', 'dist/settings-screen/settings.js')
