/* Browser-side vault crypto (WebCrypto). The passphrase and key never leave the browser.
 * Blob format (matches crypto.vault_seal in Python):
 *   "SV1" | salt(16) | nonce(12) | AES-256-GCM(ciphertext || tag)
 * Key: PBKDF2-HMAC-SHA256, 210,000 iterations. */
const VaultCrypto = (() => {
  const MAGIC = new TextEncoder().encode("SV1");
  const ITER = 210000;

  async function deriveKey(passphrase, salt) {
    const base = await crypto.subtle.importKey("raw", new TextEncoder().encode(passphrase), "PBKDF2", false, ["deriveKey"]);
    return crypto.subtle.deriveKey({ name: "PBKDF2", salt, iterations: ITER, hash: "SHA-256" }, base,
      { name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]);
  }

  async function seal(passphrase, text) {
    const salt = crypto.getRandomValues(new Uint8Array(16));
    const nonce = crypto.getRandomValues(new Uint8Array(12));
    const key = await deriveKey(passphrase, salt);
    const ct = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv: nonce }, key, new TextEncoder().encode(text)));
    const out = new Uint8Array(MAGIC.length + 16 + 12 + ct.length);
    out.set(MAGIC, 0); out.set(salt, 3); out.set(nonce, 19); out.set(ct, 31);
    return toB64(out);
  }

  async function open(passphrase, b64) {
    const buf = fromB64(b64);
    if (buf.length < 47 || String.fromCharCode(...buf.slice(0, 3)) !== "SV1") throw new Error("Not a SubTrack vault");
    const key = await deriveKey(passphrase, buf.slice(3, 19));
    try {
      return new TextDecoder().decode(await crypto.subtle.decrypt({ name: "AES-GCM", iv: buf.slice(19, 31) }, key, buf.slice(31)));
    } catch (e) {
      throw new Error("Wrong passphrase or corrupted vault");
    }
  }

  function toB64(bytes) { let s = ""; bytes.forEach(b => s += String.fromCharCode(b)); return btoa(s); }
  function fromB64(b64) { return Uint8Array.from(atob(b64), c => c.charCodeAt(0)); }

  return { seal, open };
})();
