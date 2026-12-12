export const extractionFixture = {
  schemaVersion: 2,
  lang: 'en',
  coverage: 'complete',
  warnings: [],
  concepts: [
    {
      localId: 'mqtt',
      name: 'MQTT',
      aliases: [],
      summary: 'MQTT uses a broker.',
      contentStatus: 'explained',
      evidenceQuotes: ['MQTT uses a broker.'],
    },
    {
      localId: 'broker',
      name: 'Broker',
      aliases: [],
      summary: 'A broker is mentioned in the MQTT passage.',
      contentStatus: 'mentioned_only',
      evidenceQuotes: ['MQTT uses a broker.'],
    },
  ],
  relations: [
    {
      fromLocalId: 'mqtt',
      toLocalId: 'broker',
      type: 'uses',
      label: 'uses',
      origin: 'stated',
      evidenceQuotes: ['MQTT uses a broker.'],
    },
  ],
};
