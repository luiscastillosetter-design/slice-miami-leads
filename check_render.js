const http = require('http');

(async () => {
  try {
    const response = await new Promise((resolve, reject) => {
      http.get('http://127.0.0.1:8050/api/leads', resolve).on('error', reject);
    });
    
    let data = '';
    response.on('data', chunk => data += chunk);
    response.on('end', () => {
      const json = JSON.parse(data);
      console.log(`✓ API retorna ${json.leads.length} leads`);
      console.log(`✓ Estados disponibles: ${json.estados.length}`);
      if (json.leads.length > 0) {
        console.log(`✓ Primer lead: ${json.leads[0].nombre} (${json.leads[0].zona})`);
      }
      process.exit(0);
    });
  } catch (err) {
    console.error('✗ Error:', err.message);
    process.exit(1);
  }
})();
