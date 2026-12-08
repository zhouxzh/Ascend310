local function title(block, wrapper, prefix)
  if not block or block.t ~= 'Para' or #block.content ~= 1 then return nil end
  local styled = block.content[1]
  if styled.t ~= wrapper then return nil end
  local inlines = styled.content
  if #inlines == 0 or inlines[1].t ~= 'Str' then return nil end
  local text, count = inlines[1].text:gsub('^' .. prefix .. '%d+　', '', 1)
  if count == 0 then return nil end
  if text == '' then inlines:remove(1) else inlines[1].text = text end
  return { pandoc.Plain(inlines) }
end

function Blocks(blocks)
  local result = pandoc.List()
  local index = 1
  while index <= #blocks do
    local block = blocks[index]
    local next_block = blocks[index + 1]
    if block.t == 'Figure' then
      local caption = title(next_block, 'Emph', '图')
      if caption then
        block.caption.long = caption
        index = index + 1
      end
    elseif next_block and next_block.t == 'Table' then
      local caption = title(block, 'Strong', '表')
      if caption then
        next_block.caption.long = caption
        block = next_block
        index = index + 1
      end
    elseif block.t == 'CodeBlock' and block.classes:includes('mermaid') then
      local caption = title(next_block, 'Emph', '图')
      if caption then
        result:insert(block)
        local contents = pandoc.write(pandoc.Pandoc(caption), 'latex'):gsub('%s+$', '')
        block = pandoc.RawBlock('latex', '\\captionof{figure}{' .. contents .. '}')
        index = index + 1
      end
    end
    result:insert(block)
    index = index + 1
  end
  return result
end
