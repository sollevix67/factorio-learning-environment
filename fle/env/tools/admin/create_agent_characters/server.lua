
-- Function to convert HSV to RGB
local function hsv_to_rgb(h, s, v)
    local r, g, b
    local i = math.floor(h * 6)
    local f = h * 6 - i
    local p = v * (1 - s)
    local q = v * (1 - f * s)
    local t = v * (1 - (1 - f) * s)
    
    i = i % 6
    
    if i == 0 then r, g, b = v, t, p
    elseif i == 1 then r, g, b = q, v, p
    elseif i == 2 then r, g, b = p, v, t
    elseif i == 3 then r, g, b = p, q, v
    elseif i == 4 then r, g, b = t, p, v
    elseif i == 5 then r, g, b = v, p, q
    end
    
    return {r = r, g = g, b = b, a = 1.0}
end

-- Function to generate a color based on the agent index
local function generate_agent_color(index, total_agents)
    local hue = (index - 1) / total_agents
    local saturation = 1.0
    local value = 1.0
    return hsv_to_rgb(hue, saturation, value)
end

-- Create agent characters script
storage.actions.create_agent_characters = function(num_agents, preserve_existing)
    local surface = game.surfaces[1]
    storage.agent_characters = storage.agent_characters or {}
    if not preserve_existing then
        for _, entity in pairs(surface.find_entities_filtered{type = "character"}) do
            entity.destroy()
        end
        for _, char in pairs(storage.agent_characters) do
            if char and char.valid then
                char.destroy()
            end
        end
        storage.agent_characters = {}
    end
    
    -- Keep existing agents and their inventories when attaching to a live game.
    for i = 1, num_agents do
        local char = storage.agent_characters[i]
        if not char or not char.valid then
            local position = {x = 0, y = (i - 1) * 2}
            if preserve_existing then
                position = surface.find_non_colliding_position("character", position, 32, 0.5) or position
            end
            char = surface.create_entity{
                name = "character",
                position = position,
                force = game.forces.player
            }
            if num_agents > 1 then
                char.color = generate_agent_color(i, num_agents)
            end
            storage.agent_characters[i] = char
        end
    end

    -- Set the first character as the main player
    player = storage.agent_characters[1]
    if not preserve_existing then
        player.surface.always_day = true
    end
end
