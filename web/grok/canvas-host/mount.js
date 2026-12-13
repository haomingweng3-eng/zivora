
async function mount(){if(window.__sandCanvasBeforeMount)await window.__sandCanvasBeforeMount;var bundle=window.__sandCanvasBundle;if(!bundle)return;var runtimeUrl=URL.createObjectURL(new Blob([bundle.runtimeEsm],{type:'text/javascript'}));try{var runtimeModule=await import(runtimeUrl);var userUrl=URL.createObjectURL(new Blob([bundle.userModule],{type:'text/javascript'}));try{await runtimeModule.mountCanvas(userUrl)}finally{URL.revokeObjectURL(userUrl)}}finally{URL.revokeObjectURL(runtimeUrl)}}
mount().catch(window.__sandCanvasShowError);
