// The public name of the platform, as the proxy wrote it into `index.html` (`<meta name="application-name">`, from
// EARTHX_PUBLIC_NAME; `deploy/proxy/Caddyfile`). It is read from the page, not fetched: the title of the tab, the link
// preview and the texts of the viewer then carry one value without a request or a flash of the old name. A page the proxy
// did not render (the dev server without the variable, a test) or one that holds an unrendered template action has no
// name: the internal one stands in.

export const FALLBACK_NAME = 'EarthX';

export function publicName(doc: Pick<Document, 'querySelector'> | undefined = typeof document === 'undefined' ? undefined : document): string {
  const content = doc?.querySelector('meta[name="application-name"]')?.getAttribute('content')?.trim() ?? '';
  return content === '' || content.includes('{{') ? FALLBACK_NAME : content;
}
