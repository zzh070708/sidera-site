(function (root, factory) {
  'use strict';
  var api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.PREDICT = api;
})(typeof window !== 'undefined' ? window : globalThis, function () {
  'use strict';
  var DEG = Math.PI / 180;

  function fail(message) { throw new Error(message); }
  function finite(v, name) {
    if (typeof v !== 'number' || !isFinite(v)) fail(name + ' 必须是有限数值');
    return v;
  }
  function decode64(value) {
    if (typeof atob === 'function') {
      var raw = atob(value);
      return Uint8Array.from(raw, function (ch) { return ch.charCodeAt(0); });
    }
    return new Uint8Array(Buffer.from(value, 'base64'));
  }
  function decodeU32(value) {
    var bytes = decode64(value);
    var copy = new Uint8Array(bytes.length);
    copy.set(bytes);
    return new Uint32Array(copy.buffer);
  }
  function decodeBytes(value) { return decode64(value); }
  function signed32(value) { return value >= 2147483648 ? value - 4294967296 : value; }
  function normalizeIndex(catalog) {
    if (!catalog || !Number.isInteger(catalog.n) || catalog.n < 1) fail('星表索引无效');
    var ids = decodeU32(catalog.ids);
    var ra = decodeU32(catalog.ra_e5);
    var dec = decodeU32(catalog.dec_e5);
    if (ids.length !== catalog.n || ra.length !== catalog.n || dec.length !== catalog.n) fail('星表索引长度不一致');
    var pmra = catalog.pmra_mas_e3 ? decodeU32(catalog.pmra_mas_e3) : null;
    var pmdec = catalog.pmdec_mas_e3 ? decodeU32(catalog.pmdec_mas_e3) : null;
    var pmKnown = catalog.pm_known ? decodeBytes(catalog.pm_known) : null;
    if ((pmra || pmdec) && (!pmra || !pmdec || pmra.length !== catalog.n || pmdec.length !== catalog.n)) fail('自行索引长度不一致');
    if (pmKnown && pmKnown.length !== catalog.n) fail('自行可用标记长度不一致');
    return { ids: ids, ra: ra, dec: dec, pmra: pmra, pmdec: pmdec, pmKnown: pmKnown, n: catalog.n };
  }
  function idOf(catalog, index) {
    var normalized = normalizeIndex(catalog);
    if (index < 0 || index >= normalized.n) fail('恒星下标越界');
    return catalog.catalog_version + ':' + normalized.ids[index];
  }
  function indexOfId(catalog, starId) {
    var normalized = normalizeIndex(catalog);
    var prefix = catalog.catalog_version + ':';
    if (typeof starId !== 'string' || starId.indexOf(prefix) !== 0) fail('star_id 版本前缀不匹配');
    var id = Number(starId.slice(prefix.length));
    if (!Number.isSafeInteger(id)) fail('HYG ID 无效');
    for (var i = 0; i < normalized.n; i++) if (normalized.ids[i] === id) return i;
    return -1;
  }
  function properMotion(raDeg, decDeg, pmraMasYr, pmdecMasYr, years) {
    finite(raDeg, 'ra'); finite(decDeg, 'dec'); finite(pmraMasYr, 'pmraMasYr'); finite(pmdecMasYr, 'pmdecMasYr'); finite(years, 'years');
    if (Math.abs(decDeg) >= 90) fail('自行归算不支持天极');
    var ra = raDeg * DEG, dec = decDeg * DEG;
    var pmra = pmraMasYr * DEG / 3600000;
    var pmdec = pmdecMasYr * DEG / 3600000;
    return {
      ra: ((ra + pmra * years / Math.max(0.01, Math.cos(dec))) / DEG % 360 + 360) % 360,
      dec: (dec + pmdec * years) / DEG
    };
  }
  function precessJ2000(raDeg, decDeg, utcMs) {
    finite(raDeg, 'ra'); finite(decDeg, 'dec'); finite(utcMs, 'utcMs');
    var centuries = (utcMs - Date.UTC(2000, 0, 1, 12)) / (86400000 * 36525);
    var arcsec = DEG / 3600;
    var zeta = (2306.2181 * centuries + 0.30188 * centuries * centuries + 0.017998 * Math.pow(centuries, 3)) * arcsec;
    var z = (2306.2181 * centuries + 1.09468 * centuries * centuries + 0.018203 * Math.pow(centuries, 3)) * arcsec;
    var theta = (2004.3109 * centuries - 0.42665 * centuries * centuries - 0.041833 * Math.pow(centuries, 3)) * arcsec;
    var ra = raDeg * DEG, dec = decDeg * DEG;
    var a = Math.cos(dec) * Math.sin(ra + zeta);
    var b = Math.cos(theta) * Math.cos(dec) * Math.cos(ra + zeta) - Math.sin(theta) * Math.sin(dec);
    var c = Math.sin(theta) * Math.cos(dec) * Math.cos(ra + zeta) + Math.cos(theta) * Math.sin(dec);
    return { ra: (Math.atan2(a, b) / DEG + z / DEG + 360) % 360, dec: Math.asin(Math.max(-1, Math.min(1, c))) / DEG };
  }
  function equatorialAtDate(raJ2000, decJ2000, pmraMasYr, pmdecMasYr, utcMs, pmKnown) {
    var years = (utcMs - Date.UTC(2000, 0, 1, 12)) / (86400000 * 365.25);
    var moved = pmKnown === false ? { ra: raJ2000, dec: decJ2000 } : properMotion(raJ2000, decJ2000, pmraMasYr, pmdecMasYr, years);
    var precessed = precessJ2000(moved.ra, moved.dec, utcMs);
    return {
      ra: precessed.ra, dec: precessed.dec, ra_j2000: raJ2000, dec_j2000: decJ2000,
      pmra_mas_yr: pmKnown === false ? null : pmraMasYr, pmdec_mas_yr: pmKnown === false ? null : pmdecMasYr,
      proper_motion_known: pmKnown !== false,
      epoch_model: 'J2000 plus linear proper motion, IAU-1976 precession to mean equinox of date; UTC approximates TT; nutation and aberration not modeled'
    };
  }
  function precessionMatrix(utcMs) {
    finite(utcMs, 'utcMs');
    function vector(ra, dec) {
      var p = precessJ2000(ra, dec, utcMs), r = p.ra * DEG, d = p.dec * DEG;
      return [Math.cos(d) * Math.cos(r), Math.cos(d) * Math.sin(r), Math.sin(d)];
    }
    var x = vector(0, 0), y = vector(90, 0), z = vector(0, 90);
    return [x[0], x[1], x[2], y[0], y[1], y[2], z[0], z[1], z[2]];
  }
  function propagateVector(x, y, z, pmraMasE3, pmdecMasE3, pmKnown, utcMs, matrix, out) {
    var norm = Math.sqrt(x * x + y * y + z * z);
    if (!(norm > 0) || !isFinite(norm)) fail('invalid equatorial vector');
    x /= norm; y /= norm; z /= norm;
    var target = out || [0, 0, 0], dec = Math.asin(Math.max(-1, Math.min(1, z)));
    if (pmKnown) {
      var years = (utcMs - Date.UTC(2000, 0, 1, 12)) / (86400000 * 365.25);
      var ra = Math.atan2(y, x), cd = Math.cos(dec);
      ra += (pmraMasE3 / 1000) * DEG / 3600000 * years / Math.max(0.01, cd);
      dec += (pmdecMasE3 / 1000) * DEG / 3600000 * years;
      cd = Math.cos(dec);
      x = cd * Math.cos(ra); y = cd * Math.sin(ra); z = Math.sin(dec);
    }
    var e = matrix || precessionMatrix(utcMs);
    target[0] = e[0] * x + e[3] * y + e[6] * z;
    target[1] = e[1] * x + e[4] * y + e[7] * z;
    target[2] = e[2] * x + e[5] * y + e[8] * z;
    return target;
  }
  function horizontal(raDeg, decDeg, latitude, longitude, utcMs) {
    finite(raDeg, 'ra'); finite(decDeg, 'dec');
    finite(latitude, 'latitude'); finite(longitude, 'longitude'); finite(utcMs, 'utcMs');
    if (Math.abs(latitude) > 90 || Math.abs(longitude) > 180) fail('经纬度越界');
    var days = (utcMs - Date.UTC(2000, 0, 1, 12, 0, 0)) / 86400000;
    var gmst = (18.697374558 + 24.06570982441908 * days) % 24;
    var lst = ((gmst + longitude / 15) % 24 + 24) % 24;
    var theta = lst * 15 * DEG, phi = latitude * DEG;
    var ra = raDeg * DEG, dec = decDeg * DEG;
    var east = -Math.sin(theta) * Math.cos(dec) * Math.cos(ra) + Math.cos(theta) * Math.cos(dec) * Math.sin(ra);
    var up = Math.cos(phi) * Math.cos(theta) * Math.cos(dec) * Math.cos(ra) +
      Math.cos(phi) * Math.sin(theta) * Math.cos(dec) * Math.sin(ra) + Math.sin(phi) * Math.sin(dec);
    var north = -Math.sin(phi) * Math.cos(theta) * Math.cos(dec) * Math.cos(ra) -
      Math.sin(phi) * Math.sin(theta) * Math.cos(dec) * Math.sin(ra) + Math.cos(phi) * Math.sin(dec);
    var altitude = Math.asin(Math.max(-1, Math.min(1, up))) / DEG;
    var azimuth = (Math.atan2(east, north) / DEG + 360) % 360;
    return { altitude: altitude, azimuth: azimuth, sin_altitude: up };
  }
  function magnitudeAt(magnitudes, index) {
    var value = magnitudes[index];
    if (magnitudes instanceof Uint8Array) value = value / 255 * 16.5 - 1.5;
    return finite(value, 'magnitude');
  }
  function predictTargets(input) {
    if (!input || !Array.isArray(input.target_star_ids)) fail('target_star_ids 必须是数组');
    var catalog = input.catalog;
    var normalized = normalizeIndex(catalog);
    var ms = Date.parse(input.prediction_at);
    if (!isFinite(ms)) fail('prediction_at 无效');
    var site = input.site;
    var k = finite(input.k == null ? 0.26 : input.k, 'k');
    var limit = finite(site.limiting_magnitude, 'limiting_magnitude');
    return input.target_star_ids.map(function (starId) {
      var index = indexOfId(catalog, starId);
      if (index < 0) fail('目标星不在星表中: ' + starId);
      var rawDec = normalized.dec[index];
      var ra = normalized.ra[index] / 100000;
      var dec = rawDec >= 2147483648 ? (rawDec - 4294967296) / 100000 : rawDec / 100000;
      var pmra = normalized.pmra ? signed32(normalized.pmra[index]) / 1000 : 0;
      var pmdec = normalized.pmdec ? signed32(normalized.pmdec[index]) / 1000 : 0;
      var pmKnown = normalized.pmKnown ? normalized.pmKnown[index] === 1 : false;
      var eq = equatorialAtDate(ra, dec, pmra, pmdec, ms, pmKnown);
      var magnitude = magnitudeAt(input.magnitudes, index);
      var h = horizontal(eq.ra, eq.dec, site.latitude, site.longitude, ms);
      var airmass = 1 / Math.max(h.sin_altitude, 0.02);
      var effective = magnitude + k * (airmass - 1);
      return {
        star_id: starId,
        hyg_id: normalized.ids[index],
        catalog_index: index,
        ra: eq.ra,
        dec: eq.dec,
        ra_j2000: eq.ra_j2000,
        dec_j2000: eq.dec_j2000,
        pmra_mas_yr: eq.pmra_mas_yr,
        pmdec_mas_yr: eq.pmdec_mas_yr,
        proper_motion_known: eq.proper_motion_known,
        epoch_model: eq.epoch_model,
        altitude: h.altitude,
        sin_altitude: h.sin_altitude,
        azimuth: h.azimuth,
        magnitude: magnitude,
        effective_magnitude: effective,
        limiting_magnitude: limit,
        k_extinction: k,
        predicted_visible: h.sin_altitude > 0.01 && effective <= limit
      };
    });
  }
  function selectDemoTargets(catalog, magnitudes) {
    var normalized = normalizeIndex(catalog);
    var candidates = [];
    for (var i = 0; i < normalized.n; i++) {
      var rawDec = normalized.dec[i];
      var dec = rawDec >= 2147483648 ? (rawDec - 4294967296) / 100000 : rawDec / 100000;
      var magnitude = magnitudeAt(magnitudes, i);
      if (magnitude <= 6.5 && dec > -20 && dec < 70) candidates.push(i);
    }
    candidates.sort(function (a, b) { return magnitudeAt(magnitudes, a) - magnitudeAt(magnitudes, b) || normalized.ids[a] - normalized.ids[b]; });
    if (candidates.length < 8) fail('演示候选星不足');
    var picked = [0, 1, 2, 3, Math.floor(candidates.length * 0.45), Math.floor(candidates.length * 0.65),
      Math.floor(candidates.length * 0.82), candidates.length - 1];
    return Array.from(new Set(picked)).map(function (idx) {
      return catalog.catalog_version + ':' + normalized.ids[candidates[idx]];
    });
  }
  return {
    normalizeIndex: normalizeIndex,
    idOf: idOf,
    indexOfId: indexOfId,
    horizontal: horizontal,
    properMotion: properMotion,
    precessJ2000: precessJ2000,
    precessionMatrix: precessionMatrix,
    propagateVector: propagateVector,
    equatorialAtDate: equatorialAtDate,
    predictTargets: predictTargets,
    selectDemoTargets: selectDemoTargets
  };
});
