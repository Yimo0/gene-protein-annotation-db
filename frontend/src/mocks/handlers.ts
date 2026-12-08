import { catalogHandlers } from './catalog'
import { setHandlers } from './sets'
import { curationHandlers } from './curation'

export const handlers = [...catalogHandlers, ...setHandlers, ...curationHandlers]
