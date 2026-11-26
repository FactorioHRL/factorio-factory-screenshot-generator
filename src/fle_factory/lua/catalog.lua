local data={version=script.active_mods.base,recipes={},entities={},resources={}}
for name,r in pairs(prototypes.recipe) do
    local ingredients={}
    local products={}
    for _,i in pairs(r.ingredients) do ingredients[#ingredients+1]={name=i.name,type=i.type,amount=i.amount} end
    for _,p in pairs(r.products) do
        products[#products+1]={name=p.name,type=p.type,amount=p.amount or ((p.amount_min+p.amount_max)/2),probability=p.probability or 1}
    end
    data.recipes[name]={name=name,category=r.category,energy=r.energy,ingredients=ingredients,products=products}
end
for name,e in pairs(prototypes.entity) do
    if e.crafting_categories or e.type=='mining-drill' or e.type=='offshore-pump' or e.type=='pumpjack' or e.type=='electric-pole' then
        local boxes={}
        for _,b in pairs(e.fluidbox_prototypes or {}) do
            local connections={}
            for _,c in pairs(b.pipe_connections) do
                connections[#connections+1]={position=c.positions and c.positions[1] or c.position, direction=c.direction, connection_type=c.connection_type}
            end
            boxes[#boxes+1]={production_type=b.production_type,connections=connections}
        end
        local speed=1
        if e.type=='assembling-machine' or e.type=='furnace' then speed=e.get_crafting_speed() end
        local mining=nil
        if e.type=='mining-drill' then mining=e.mining_speed end
        data.entities[name]={name=name,type=e.type,width=e.tile_width,height=e.tile_height,speed=speed,categories=e.crafting_categories,fluidboxes=boxes,mining_speed=mining}
    elseif e.type=='resource' then
        local products={}
        for _,p in pairs(e.mineable_properties.products or {}) do products[#products+1]={name=p.name,amount=p.amount or 1,type=p.type} end
        data.resources[name]={products=products,mining_time=e.mineable_properties.mining_time}
    end
end
return data
