(async function () {
  'use strict';
  if (location.origin !== 'https://store.steampowered.com') {
    alert('Open the official Steam Store, sign in, then click this bookmark again.');
    return;
  }
  const previous = document.getElementById('steam-notion-family-export');
  if (previous) previous.remove();
  const panel = document.createElement('section');
  panel.id = 'steam-notion-family-export';
  panel.setAttribute('role', 'status');
  panel.style.cssText = 'position:fixed;top:24px;right:24px;z-index:2147483647;max-width:420px;width:calc(100vw - 48px);padding:24px;background:#fff;color:#1a1a1a;border:2px solid #262626;box-shadow:4px 4px 0 #0003;font:500 15px/1.55 system-ui;';
  const title = document.createElement('strong');
  title.textContent = 'Steam family export';
  const status = document.createElement('p');
  status.textContent = 'Reading your family library…';
  const close = document.createElement('button');
  close.textContent = 'Close';
  close.style.cssText = 'background:white;color:#1a1a1a;border:2px solid #262626;padding:8px 16px;cursor:pointer;font:700 13px system-ui;';
  close.onclick = () => panel.remove();
  panel.append(title, status, close);
  document.body.append(panel);
  let blobUrl;
  const clean = () => { if (blobUrl) URL.revokeObjectURL(blobUrl); };
  close.addEventListener('click', clean);
  try {
    function readInteger(bytes, position) {
      let value = 0n;
      for (let shift = 0n; shift < 70n; shift += 7n) {
        if (position >= bytes.length) throw Error('Steam returned an incomplete file.');
        const byte = bytes[position++];
        value |= BigInt(byte & 127) << shift;
        if (byte < 128) {
          if (value > 18446744073709551615n) break;
          return [value, position];
        }
      }
      throw Error('Steam returned an invalid integer.');
    }
    function decode(bytes) {
      const fields = new Map();
      let position = 0;
      while (position < bytes.length) {
        let tag, value;
        [tag, position] = readInteger(bytes, position);
        const field = Number(tag >> 3n), wire = Number(tag & 7n);
        if (!field) throw Error('Steam returned an unsupported response.');
        if (wire === 0) {
          [value, position] = readInteger(bytes, position);
        } else if (wire === 1 || wire === 5) {
          const size = wire === 1 ? 8 : 4;
          if (position + size > bytes.length) throw Error('Steam returned an incomplete file.');
          value = 0n;
          for (let i = 0; i < size; i++) value |= BigInt(bytes[position++]) << BigInt(8 * i);
        } else if (wire === 2) {
          let size;
          [size, position] = readInteger(bytes, position);
          if (size > BigInt(bytes.length - position)) throw Error('Steam returned an incomplete file.');
          value = bytes.slice(position, position + Number(size));
          position += Number(size);
        } else throw Error('Steam returned an unsupported response.');
        if (!fields.has(field)) fields.set(field, []);
        fields.get(field).push(value);
      }
      return fields;
    }
    const first = (fields, field) => fields.get(field)?.[0];
    const integer = (fields, field) => {
      const value = first(fields, field);
      return typeof value === 'bigint' && value <= 4294967295n ? Number(value) : undefined;
    };
    const text = (fields, field) => {
      const value = first(fields, field);
      return value instanceof Uint8Array ? new TextDecoder('utf-8', {fatal:true}).decode(value) : '';
    };
    async function request(method, bytes) {
      const encoded = btoa(String.fromCharCode(...bytes));
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 30000);
      try {
        const response = await fetch('/um/FamilyGroups/' + method + '/?input_protobuf_encoded=' + encodeURIComponent(encoded), {
          credentials: 'same-origin', cache: 'no-store', signal: controller.signal,
          headers: {'Accept':'application/octet-stream'}
        });
        const result = response.headers.get('x-eresult');
        if (!response.ok || (result && result !== '1')) throw Error('Steam did not authorize ' + method + ' (HTTP ' + response.status + (result ? ', result ' + result : '') + '). Refresh the Steam page and sign in again.');
        const data = new Uint8Array(await response.arrayBuffer());
        if (!data.length) throw Error('Steam returned no data. Sign in on this Steam Store tab, refresh it, then try again.');
        if (data.length > 10 * 1024 * 1024) throw Error('Steam returned more than 10 MB. This export cannot be imported.');
        return decode(data);
      } finally { clearTimeout(timeout); }
    }
    const library = await request('GetSharedLibraryApps', [9,0,0,0,0,0,0,0,0,16,1,24,1,56,1]);
    const owner = first(library, 2);
    if (typeof owner !== 'bigint' || !/^7656119\d{10}$/.test(String(owner))) throw Error('Steam did not identify the export account. Make sure you are signed in.');
    const apps = [];
    for (const raw of library.get(1) || []) {
      if (!(raw instanceof Uint8Array)) continue;
      const fields = decode(raw);
      const appid = integer(fields, 1), name = text(fields, 6);
      if (!appid || !name) continue;
      const app = {appid, name, app_type:integer(fields, 14) ?? 1};
      const minutes = integer(fields, 13), last = integer(fields, 12);
      if (minutes !== undefined) app.rt_playtime = minutes;
      if (last !== undefined) app.rt_last_played = last;
      const icon = text(fields, 9);
      if (/^[a-f\d]{40}$/i.test(icon)) app.img_icon_hash = icon;
      apps.push(app);
    }
    if (!apps.length) throw Error('Steam returned no library games. Check your family membership and try again.');
    // Optional read-only summary: retain only this account's entries. Never export
    // other members' SteamIDs, owners, playtimes, or family metadata.
    let summaryLoaded = false;
    try {
      status.textContent = 'Reading your personal playtime summary…';
      const group = await request('GetFamilyGroupForUser', [16,0]);
      const groupId = first(group, 1);
      if (typeof groupId !== 'bigint' || groupId === 0n) throw Error('Family group unavailable.');
      const bytes = [9];
      for (let i = 0; i < 8; i++) bytes.push(Number((groupId >> BigInt(i * 8)) & 255n));
      const summary = await request('GetPlaytimeSummary', bytes);
      const byId = new Map(apps.map(app => [app.appid, app]));
      for (const raw of summary.get(1) || []) {
        if (!(raw instanceof Uint8Array)) continue;
        const entry = decode(raw);
        if (first(entry, 1) !== owner) continue;
        const app = byId.get(integer(entry, 2));
        if (!app) continue;
        const seconds = integer(entry, 5), latest = integer(entry, 4);
        if (seconds !== undefined) app.rt_playtime = Math.max(app.rt_playtime || 0, Math.floor(seconds / 60));
        if (latest !== undefined) app.rt_last_played = Math.max(app.rt_last_played || 0, latest);
      }
      summaryLoaded = true;
    } catch (_) { /* The library export remains usable when the summary is unavailable. */ }
    const payload = {response:{owner_steamid:String(owner), apps}, export_info:{personal_summary_loaded:summaryLoaded}};
    const blob = new Blob([JSON.stringify(payload)], {type:'application/json'});
    if (blob.size > 10 * 1024 * 1024) throw Error('This family export exceeds the 10 MB import limit.');
    blobUrl = URL.createObjectURL(blob);
    const save = document.createElement('a');
    save.href = blobUrl;
    save.download = 'family-library.json';
    save.textContent = 'Save family-library.json';
    save.style.cssText = 'display:block;margin:16px 0;color:#1a1a1a;text-decoration:underline;font-weight:700;';
    panel.insertBefore(save, close);
    status.textContent = apps.length + ' library games read. Save the file, then import it in the local Sync tool.' + (summaryLoaded ? '' : ' The separate personal playtime summary was unavailable; some time fields may be missing.');
  } catch (error) {
    status.textContent = error.name === 'AbortError' ? 'Steam timed out. Refresh the Steam page and try again.' : (error.message || 'Export failed. Refresh Steam and try again.');
  }
})();
