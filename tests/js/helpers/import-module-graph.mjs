import { readFile } from "node:fs/promises";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

export async function moduleGraphDataUrl(moduleUrl, cache = new Map()) {
  const resolvedUrl = moduleUrl instanceof URL ? moduleUrl : new URL(moduleUrl);
  const cacheKey = resolvedUrl.href;
  if (cache.has(cacheKey)) return cache.get(cacheKey);

  const source = await readFile(resolvedUrl, "utf8");
  const specifiers = [
    ...source.matchAll(/\bfrom\s+["'](\.[^"']+)["']/gu),
    ...source.matchAll(/\bimport\s+["'](\.[^"']+)["']/gu),
  ].map((match) => match[1]);
  let bundled = source;
  for (const specifier of new Set(specifiers)) {
    const dependencyUrl = await moduleGraphDataUrl(
      new URL(specifier, resolvedUrl),
      cache,
    );
    bundled = bundled.replaceAll(`"${specifier}"`, JSON.stringify(dependencyUrl));
    bundled = bundled.replaceAll(`'${specifier}'`, JSON.stringify(dependencyUrl));
  }
  const url = dataModule(bundled);
  cache.set(cacheKey, url);
  return url;
}

export async function importModuleGraph(moduleUrl) {
  return import(await moduleGraphDataUrl(moduleUrl));
}
