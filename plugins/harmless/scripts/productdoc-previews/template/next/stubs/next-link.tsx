// Stub of next/link for the product-doc preview: renders a plain anchor that does not navigate.
import React from 'react'

type LinkProps = React.AnchorHTMLAttributes<HTMLAnchorElement> & {
  href: string | { pathname?: string }
  prefetch?: boolean
  replace?: boolean
  scroll?: boolean
  shallow?: boolean
  passHref?: boolean
  legacyBehavior?: boolean
}

export default function Link({ href, prefetch, replace, scroll, shallow, passHref, legacyBehavior, ...rest }: LinkProps) {
  const url = typeof href === 'string' ? href : (href.pathname ?? '#')
  return <a href={url} onClick={(event) => event.preventDefault()} {...rest} />
}
