const assert=require("node:assert/strict")
const {load,project,correct,names,says}=require("./capture.js")
const input={game_id:"demo",events:[
 {kind:"hp",ms:500,actor:"p1:1",data:{lower:.5,upper:.6}},
 {kind:"move",ms:1000,data:{move:"Surf"},targets:null},
 {kind:"faint",ms:2000,actor:"p2:1",data:{}}
]}
const session=load(input)
correct(session,0,{actor:"p1:2"})
correct(session,1,{actor:"p1:2",move:"Protect",targets:[]})
const rows=project(load(JSON.parse(JSON.stringify(session))))
assert.equal(rows[1].data.move,"Protect")
assert.deepEqual(rows[1].known["p1:2"].hp,[.5,.6])
assert.equal(rows[1].known["p1:1"],undefined)
assert.equal(input.events[1].data.move,"Surf")
assert.equal(session.history.length,2)
assert.throws(()=>correct(session,0,{actor:"unknown"}))
assert.throws(()=>load({events:[]}))
assert.equal(project(load({capture:{events:[{data:{},kind:"unknown",evidence:{ref:"ms:300"}}]}}))[0].ms,300)
const team=load({events:[
 {kind:"preview",ms:0,actor:"p1:3",data:{name:"Rex",details:"Registeel"}},
 {kind:"preview",ms:0,actor:"p2:1",data:{name:"Latios",details:"Latios"}},
 {kind:"hp",ms:9,turn:1,actor:"p1:3",data:{lower:.5,upper:.5,display:"95/187"}}
]})
assert.deepEqual(names(team),{"p1:3":"Rex (Registeel)","p2:1":"Latios"})
assert.equal(says(project(team)[2]),"HP 95/187")
console.log("Capture checks passed")
