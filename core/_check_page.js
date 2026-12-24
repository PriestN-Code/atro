const fs=require('fs');const vm=require('vm');
const s=fs.readFileSync(process.argv[2],'utf8');
const a=s.lastIndexOf('<script>')+8, b=s.lastIndexOf('</script>');
const js=s.slice(a,b);
try{ new vm.Script(js,{filename:'page.js'}); console.log('JS OK'); }catch(e){ console.log('JS ERR', e.message); const m=/page\.js:(\d+)/.exec(e.stack||''); if(m){const L=js.split('\n');const n=+m[1];console.log(n, L.slice(n-2,n+1).join('\n'));} }
const i=s.indexOf('<script id="data"'), j=s.indexOf('</script>',i);
try{ JSON.parse(s.slice(s.indexOf('>',i)+1,j).split('<\/').join('</')); console.log('DATA OK'); }catch(e){ console.log('DATA ERR', e.message); }
