export const identityKey = (value: string) =>
  value.normalize('NFC').trim().replace(/\s+/g, ' ').toLocaleLowerCase('en');
export const incomingId = (chunkId: string, index: number) =>
  `i_${chunkId.replaceAll('-', '').toLowerCase()}_${index.toString(36)}`;
