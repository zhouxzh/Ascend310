-- Remove simple ordinal prefixes that would duplicate LaTeX section numbers.
function Header(header)
  if header.identifier:match('^src%-experiment%-case3%-ui%-') then
    -- Keep each UI screenshot and its table on dedicated pages in print.
    return { pandoc.RawBlock('latex', '\\clearpage'), header }
  end

  local first = header.content[1]
  if not first or first.t ~= 'Str' then
    return nil
  end

  if not first.text:match('^%d+[%.、%)]$') then
    return nil
  end

  table.remove(header.content, 1)
  if header.content[1] and header.content[1].t == 'Space' then
    table.remove(header.content, 1)
  end

  return header
end
