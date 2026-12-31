// Lossless column encoding for the public cyber snapshot. Repeated field
// names and values are stored once. Missing values remain missing.
export function packRecords(records) {
 const keys=[...new Set(records.flatMap(r=>Object.keys(r)))];
 return {format:1,count:records.length,columns:keys.map(key=>{
   const dict=[],lookup=new Map(),codes=[],values=[],missing=[];
   records.forEach((r,i)=>{
    if(!Object.hasOwn(r,key)){codes.push(-1);values.push(null);missing.push(i);return}
    const v=r[key],id=JSON.stringify(v);values.push(v);
    if(!lookup.has(id)){lookup.set(id,dict.length);dict.push(v)}
    codes.push(lookup.get(id));
   });
   const encoded=[key,'d',dict,codes],raw=[key,'r',values,missing];
   return JSON.stringify(encoded).length < JSON.stringify(raw).length ? encoded:raw;
 })};
}
export function unpackRecords(pack) {
 if(pack?.format!==1 || !Number.isInteger(pack.count) || pack.count<0 || pack.count>200000 || !Array.isArray(pack.columns))throw Error('Invalid cyber snapshot');
 const rows=Array.from({length:pack.count},()=>Object.create(null));
 for(const c of pack.columns){
  if(!Array.isArray(c)||c.length!==4||typeof c[0]!=='string'||!['d','r'].includes(c[1])||!Array.isArray(c[2])||!Array.isArray(c[3]))throw Error('Invalid cyber column');
  const [key,mode,values,index]=c;
  if(mode==='d'){
   if(index.length!==rows.length)throw Error('Invalid dictionary codes');
   for(let i=0;i<rows.length;i++){const n=index[i];if(n===-1)continue;if(!Number.isInteger(n)||n<0||n>=values.length)throw Error('Invalid dictionary reference');rows[i][key]=values[n]}
  }else{
   if(values.length!==rows.length)throw Error('Invalid raw column');
   const missing=new Set(index);
   for(let i=0;i<rows.length;i++)if(!missing.has(i))rows[i][key]=values[i];
  }
 }
 if(rows.some(r=>typeof r.id!=='string'||typeof r.title!=='string'||!Array.isArray(r.cves)||!Array.isArray(r.topics)))throw Error('Invalid public record');
 // JSON records retain ordinary object identity; only the decoder's temporary
 // row containers are null-prototype to avoid prototype pollution.
 return rows.map(r=>({...r}));
}
