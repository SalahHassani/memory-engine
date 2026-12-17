// Shown while the local backend isn't reachable. Polls 127.0.0.1 and opens the app as soon
// as it answers. Nothing leaves this computer.
const port = Number(new URLSearchParams(location.search).get('port')) || 8765
const app = `http://127.0.0.1:${port}/`
let tries = 0

async function check() {
  try {
    // no-cors: we only need to know the server answers; the page itself loads next.
    await fetch(`${app}api/auth/status`, { mode: 'no-cors', cache: 'no-store' })
    location.replace(app)
    return
  } catch {
    tries += 1
    if (tries === 3) {
      document.getElementById('status').textContent = 'Memory Engine is not running.'
      document.getElementById('help').hidden = false
    }
  }
  setTimeout(check, tries < 3 ? 700 : 3000)
}
check()
