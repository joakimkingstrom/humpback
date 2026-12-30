// electron-builder's afterPack: on a Mac, the widget (macos-widget/), widgets.node and airplay.node (native/)
// go into the app before electron-builder signs it. electron-builder signs the .node files with
// the rest, but leaves Contents/PlugIns alone, so the widget is signed here: with the same identity,
// its own entitlements (the sandbox and the shared folder), the hardened runtime, and a timestamp,
// as notarising wants. Without an identity (an unsigned build), it's signed ad hoc.
const { execFileSync } = require('node:child_process')
const { cpSync, mkdirSync, rmSync } = require('node:fs')
const { join } = require('node:path')

const root = join(__dirname, '..')

/** The signing identity electron-builder found (its keychain's Developer ID), if any. */
async function identity(context) {
  const { keychainFile } = await context.packager.codeSigningInfo.value
  if (!keychainFile) return null
  const found = execFileSync('security', ['find-identity', '-v', '-p', 'codesigning', keychainFile], { encoding: 'utf8' })
  const line = found.split('\n').find((l) => l.includes('Developer ID Application'))
  const hash = line && /\b([0-9A-F]{40})\b/.exec(line)
  return hash ? { hash: hash[1], keychainFile } : null
}

exports.default = async function afterPack(context) {
  if (context.electronPlatformName !== 'darwin') return
  // (A universal app is packed for each processor first, in -temp folders, then put together:
  // the widget goes into the one put together.)
  if (context.appOutDir.endsWith('-temp')) return
  const app = join(context.appOutDir, `${context.packager.appInfo.productFilename}.app`)

  execFileSync('bash', [join(root, 'macos-widget', 'build.sh'), context.packager.appInfo.version], { stdio: 'inherit' })
  execFileSync('bash', [join(root, 'native', 'build.sh')], { stdio: 'inherit' })

  const plugins = join(app, 'Contents', 'PlugIns')
  const appex = join(plugins, 'HumpbackWidget.appex')
  mkdirSync(plugins, { recursive: true })
  rmSync(appex, { recursive: true, force: true })
  cpSync(join(root, 'macos-widget', 'build', 'HumpbackWidget.appex'), appex, { recursive: true, verbatimSymlinks: true })
  for (const module of ['widgets.node', 'airplay.node'])
    cpSync(join(root, 'native', 'build', module), join(app, 'Contents', 'Resources', module))

  const signer = await identity(context)
  const entitlements = join(root, 'macos-widget', 'HumpbackWidget.entitlements')
  const args = signer
    ? [
        '--force',
        '--sign',
        signer.hash,
        '--keychain',
        signer.keychainFile,
        '--options',
        'runtime',
        '--timestamp',
        '--entitlements',
        entitlements,
        appex,
      ]
    : ['--force', '--sign', '-', '--options', 'runtime', '--entitlements', entitlements, appex]
  execFileSync('codesign', args, { stdio: 'inherit' })
  console.log(`  • the Mac widget is in the app, signed ${signer ? 'with the Developer ID' : 'ad hoc (no identity)'}`)
}
