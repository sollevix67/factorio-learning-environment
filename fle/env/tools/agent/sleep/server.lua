storage.actions.sleep = function(start_tick, ticks)
    if start_tick == nil then
        return game.tick
    end
    if game.tick - start_tick < ticks then
        return false
    end
    storage.elapsed_ticks = storage.elapsed_ticks + ticks
    return true
end
