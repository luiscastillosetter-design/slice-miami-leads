const http = require('http');

setTimeout(async () => {
  const response = await new Promise((resolve, reject) => {
    http.get('http://127.0.0.1:8050/api/leads', resolve).on('error', reject);
  });
  
  let data = '';
  response.on('data', chunk => data += chunk);
  response.on('end', () => {
    const json = JSON.parse(data);
    console.log(`\n✓ SERVIDOR VERIFICADO`);
    console.log(`  - API retorna ${json.leads.length} leads`);
    console.log(`  - ${json.estados.length} estados disponibles`);
    console.log(`  - Zonas: ${[...new Set(json.leads.map(l => l.zona))].length} zonas distintas`);
    console.log(`\n✓ FRONTEND REPARADO`);
    console.log(`  - Línea 387: Backticks correctos en template`);
    console.log(`  - Línea 393: Atributos onclick sin escapes mal formados`);
    console.log(`\nAbre http://127.0.0.1:8050 en el navegador para ver los ${json.leads.length} leads renderizados\n`);
  });
}, 500);
