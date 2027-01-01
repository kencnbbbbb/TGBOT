"use strict";
const SEED=[
 {id:"101",name:"Denim Classic",brand:"Denim",cat:"Одежда",size:"W32",fit:"L",price:5900,old:6900,status:"stock",condition:"9/10",photo:0,desc:"Тёмный деним, прямой крой. Размер по талии W32.",source:"@store_instock / 101"},
 {id:"102",name:"Nike Red",brand:"Nike",cat:"Обувь",size:"43",fit:"43",price:11900,old:null,status:"preorder",condition:"9/10",photo:1,desc:"Красные кроссовки с белой подошвой. Наличие у поставщика уточняется.",source:"@store_channel / 102"},
 {id:"103",name:"Marmont Bag",brand:"Gucci",cat:"Аксессуары",size:"OS",fit:"OS",price:34900,old:null,status:"stock",condition:"9/10",photo:2,desc:"Чёрная стёганая сумка с золотистой цепочкой.",source:"@store_instock / 103"},
 {id:"104",name:"Nike Wheat",brand:"Nike",cat:"Обувь",size:"42",fit:"42–43",price:12900,old:null,status:"transit",condition:"Новая",photo:3,desc:"Кеды карамельного оттенка. В пути в Москву.",source:"@store_channel / 104"},
 {id:"105",name:"Leather Biker",brand:"Archive",cat:"Одежда",size:"L",fit:"L",price:15900,old:null,status:"stock",condition:"8/10",photo:4,desc:"Чёрная косуха, металлические молнии.",source:"@store_instock / 105"},
 {id:"106",name:"Grey Hoodie",brand:"Archive",cat:"Одежда",size:"M",fit:"L–XL",price:4900,old:6500,status:"preorder",condition:"9/10",photo:5,desc:"Серое худи свободного кроя, посадка L–XL.",source:"@store_channel / 106"}
];
const STATUS={stock:"На руках",preorder:"Под заказ",transit:"В пути",sold:"Продано",held:"Резерв"};
const SAMPLE="Grey Hoodie / новая позиция\nБренд: Archive\nКатегория: Одежда\nРазмер: M (L–XL)\nЦена: 4.500₽\nСостояние: 9/10\n#подзаказ\nСерое худи свободного кроя.";
const ORDER_STATUS={new:"Новая заявка",confirmed:"Подтверждена",held:"Резерв",done:"Продано",cancel:"Отменена"};
const norm=s=>String(s??"").trim().toLowerCase().replace(/ё/g,"е");
const clone=o=>JSON.parse(JSON.stringify(o));
function fresh(){return {products:clone(SEED),favorites:[],orders:[],notices:[],prefs:{enabled:false,brand:"",size:"",budget:""},nextOrder:1001}}
function sizeList(x){return norm(x).replace(/[–—]/g,"-").split(/\s*[-,/]\s*/).filter(Boolean).map(s=>({"л":"l","м":"m","хл":"xl","ос":"os","one size":"os"}[s]||s))}
function sizeMatches(p,s){if(!norm(s))return true;let q=sizeList(s);let labels=[...sizeList(p.size),...sizeList(p.fit)];return q.some(k=>labels.includes(k))}
function matches(p,f={}){return (!f.q||norm([p.name,p.brand,p.desc].join(" ")).includes(norm(f.q)))&&(!f.cat||p.cat===f.cat)&&(!f.status||p.status===f.status)&&(!f.size||sizeMatches(p,f.size))&&(!f.budget||p.price<=Number(f.budget))}
function preferenceMatches(p,pr){return pr.enabled&&p.status!=="sold"&&p.status!=="held"&&matches(p,{q:pr.brand,size:pr.size,budget:pr.budget})}
function parsePost(raw,sourceKey,photo){
 let lines=String(raw).split(/\r?\n/).map(x=>x.trim()).filter(Boolean);
 let field=(re)=>lines.find(x=>re.test(x))?.replace(re,"").trim()||"";
 let name=lines[0]?.replace(/^[\p{Extended_Pictographic}\s]+/u,"").trim();
 let brand=field(/^(?:бренд|brand)\s*:\s*/i), cat=field(/^(?:категория|category)\s*:\s*/i);
 let sz=field(/^(?:размер|size)\s*:\s*/i), condition=field(/^(?:состояние|condition)\s*:\s*/i);
 let pr=field(/^(?:цена|price)\s*:\s*/i);
 let sold=lines.some(l=>/^(?:#?sold|#?продано)(?:\s|$|❌)/i.test(l)||/^\s*(?:цена|price)\s*:.*(?:\bSOLD\b|продано)/i.test(l));
 let money=pr.replace(/[\u00a0\u202f]/g," ").replace(/\s+(?:SOLD|продано).*$/i,"").replace(/\s*(?:₽|руб\.?|rub|р\.?)\s*$/i,"").trim();
 const validMoney=/^(?:\d{1,7}|\d{1,3}(?:[ .]\d{3}){1,2})$/.test(money);
 let status=sold?"sold":lines.some(l=>/^(?:#?наличие|#?наруках|на руках|в наличии)(?:\s|$)/i.test(l))?"stock":lines.some(l=>/^(?:#?подзаказ|под заказ|на заказ|#onorder)(?:\s|$)/i.test(l))?"preorder":lines.some(l=>/^(?:#?едет|#?впути|в пути)(?:\s|$)/i.test(l))?"transit":"";
 if(!name||name.length>100||!brand||!["Одежда","Обувь","Аксессуары"].includes(cat)||!sz||!status||(!validMoney&&!sold))throw Error("Проверьте название, бренд, категорию, размер, цену и статус. Неоднозначные посты остаются черновиками.");
 let size=sz.replace(/\s*\(.*\)\s*$/,"").trim(), fit=sz.match(/\(([^)]+)\)/)?.[1]?.replace(/^fit\s+/i,"")||size;
 let price=validMoney?Number(money.replace(/[ .]/g,"")):null;
 if(price!==null&&(price<1||price>1000000))throw Error("Цена вне допустимого диапазона 1–1 000 000 ₽.");
 let desc=lines.slice(1).filter(l=>! /^(?:бренд|brand|категория|category|размер|size|цена|price|состояние|condition)\s*:|^#|^(?:на руках|в наличии|под заказ|на заказ|в пути|sold|продано)(?:\s|$)/i.test(l)).join(" ");
 return {name,brand,cat,size,fit,condition:condition||"Не указано",price,status,photo:Number(photo),source:sourceKey,desc};
}
function importProduct(state,parsed){
 let p=state.products.find(x=>x.source===parsed.source);
 const previous=p?clone(p):null;
 if(parsed.status==="sold"&&!p)throw Error("Для отметки SOLD сначала нужен существующий товар.");
 if(p){let active=state.orders.some(o=>o.productId===p.id&&["confirmed","held"].includes(o.status));if(active&&parsed.status!=="sold")throw Error("Сначала обработайте подтверждённую заявку или резерв.");
   let prevPrice=p.price;Object.assign(p,parsed,{id:p.id,price:parsed.price??prevPrice,old:parsed.price&&parsed.price!==prevPrice&&parsed.price<prevPrice?prevPrice:p.old});
   if(p.status==="sold"){state.orders.filter(o=>o.productId===p.id&&["new","confirmed","held"].includes(o.status)).forEach(o=>o.status="cancel")}
 }else{p={...parsed,id:"P"+(Date.now())+"-"+state.products.length,old:null};state.products.unshift(p)}
 if(previous&&p.price<previous.price&&state.favorites.includes(p.id))state.notices.unshift({title:"Цена снизилась",text:p.name+" · "+p.price.toLocaleString("ru-RU")+" ₽",productId:p.id});
 if(!previous&&preferenceMatches(p,state.prefs))state.notices.unshift({title:"Новая вещь по подписке",text:p.name+" · "+p.price.toLocaleString("ru-RU")+" ₽",productId:p.id});
 return {updated:!!previous,product:p};
}
function placeOrder(state,id,kind){
 let p=state.products.find(x=>x.id===id);if(!p||["sold","held"].includes(p.status))throw Error("Товар недоступен.");
 if(kind==="hold"&&p.status!=="stock")throw Error("Запрашивать бронь можно только на вещи на руках.");
 if(state.orders.some(o=>o.productId===id&&["new","confirmed","held"].includes(o.status)))throw Error("Заявка на этот товар уже есть.");
 if(state.orders.filter(o=>["new","confirmed","held"].includes(o.status)).length>=2)throw Error("Не больше двух активных заявок.");
 let o={id:state.nextOrder++,productId:id,name:p.name,price:p.price,photo:p.photo,kind,status:"new",buyer:"DEMO-501",created:Date.now()};
 state.orders.unshift(o);return o;
}
function changeOrder(state,id,action){
 const o=state.orders.find(v=>v.id===id);if(!o||!["new","confirmed","held"].includes(o.status))throw Error("Заявка закрыта.");
 let p=state.products.find(v=>v.id===o.productId);
 if(action==="confirm"&&o.status==="new"&&!["sold","held"].includes(p.status)){
   o.status=o.kind==="hold"?"held":"confirmed";if(o.status==="held")p.status="held";
 }else if(action==="cancel"){if(o.status==="held"&&p.status==="held")p.status="stock";o.status="cancel"}
 else if(action==="done"&&["confirmed","held"].includes(o.status)){o.status="done";p.status="sold";state.orders.filter(v=>v.productId===p.id&&v.id!==o.id&&["new","confirmed","held"].includes(v.status)).forEach(v=>v.status="cancel")}
 else throw Error("Сначала подтвердите заявку.");
 return o;
}
if(typeof module!=="undefined")module.exports={SEED,STATUS,SAMPLE,fresh,matches,sizeMatches,parsePost,importProduct,placeOrder,changeOrder};
