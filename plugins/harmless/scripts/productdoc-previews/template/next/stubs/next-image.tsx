// Stub of next/image for the product-doc preview: renders a plain img element.
import React from 'react'

type ImageProps = React.ImgHTMLAttributes<HTMLImageElement> & { fill?: boolean; priority?: boolean; quality?: number }

export default function Image({ fill, priority, quality, ...rest }: ImageProps) {
  return <img {...rest} />
}
