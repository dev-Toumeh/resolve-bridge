-- Edit-page section packing. Never move/extend clips beside existing material.
-- All range ends are exclusive, as returned by TimelineItem:GetEnd().
return function(env, args)
  local p, tl, safe = env.project(), env.timeline(args), env.safe
  assert(type(args.timeline)=='string' and tl:GetName()==args.timeline, 'pack_section needs the timeline named explicitly')
  if args.action=='cleanup_hold' then
    assert(args.scratch and args.scratch.start>=tl:GetEndFrame()-args.scratch.duration, 'invalid hold cleanup')
    local previous=p:GetCurrentTimeline()
    local ok,why=pcall(function()
      assert(p:SetCurrentTimeline(tl),'cannot select the timeline')
      local found={}
      for _,c in ipairs(tl:GetItemListInTrack('video',args.scratch.track) or {}) do
        if c:GetStart()==args.scratch.start and c:GetEnd()==args.scratch.start+args.scratch.duration then found[#found+1]=c end
      end
      assert(#found==1,'hold scratch identity changed')
      assert(tl:DeleteClips(found,false),'cannot remove hold scratch')
    end)
    local trackOK=tl:SetTrackEnable('video',args.scratch.track,args.scratch.trackEnabled)
    local restored=p:SetCurrentTimeline(previous)
    assert(trackOK and restored,'cannot restore hold capture state')
    assert(ok,why)
    return {status='cleaned'}
  end
  local first, last, h = args.start, args['end'], args.handles or 20
  assert(type(first)=='number' and type(last)=='number' and first%1==0 and last%1==0 and first<last, 'invalid [start, end)')
  assert(type(h)=='number' and h>=0 and h%1==0, 'handles must be a nonnegative integer')
  assert(type(args.name)=='string' and args.name:match('%S'), 'name is required')
  local rows, originals, refused, warnings = {}, {}, {}, {}
  local lowest = math.huge
  for track=1,tl:GetTrackCount('video') do
    for _,c in ipairs(tl:GetItemListInTrack('video',track) or {}) do
      local s,e,name = c:GetStart(),c:GetEnd(),c:GetName()
      if s<last and e>first then
        if s<first or e>last then
          refused[#refused+1]='crosses section edge (clip or transition): '..name
        else
          local m=c:GetMediaPoolItem()
          if not m then refused[#refused+1]='pack by hand: '..name end
          if safe(tl.GetIsTrackLocked,tl,'video',track) then refused[#refused+1]='locked video track: '..track end
          local row={track=track,start=s,['end']=e,name=name,enabled=safe(c.GetClipEnabled,c),properties=safe(c.GetProperty,c) or {},
            fades=safe(c.GetFades,c),sourceStart=safe(c.GetSourceStartFrame,c),sourceEnd=safe(c.GetSourceEndFrame,c),
            left=safe(c.GetLeftOffset,c),right=safe(c.GetRightOffset,c),fusion=safe(c.GetFusionCompCount,c) or 0,
            mediaType=m and m:GetClipProperty('Type'),frames=m and tonumber(m:GetClipProperty('Frames')),
            trackEnabled=safe(tl.GetIsTrackEnabled,tl,'video',track)}
          for n=1,row.fusion do
            local comp=safe(c.GetFusionCompByIndex,c,n)
            local tools=comp and safe(comp.GetToolList,comp,false)
            if not tools then refused[#refused+1]='cannot inspect Fusion comp: '..name..' #'..n end
            for _,tool in pairs(tools or {}) do
              local attrs=safe(tool.GetAttrs,tool) or {}
              if attrs.TOOLS_RegID=='Loader' then
                refused[#refused+1]='use MediaIn: pack re-imports the comp and Loaders come back empty: '..name..' #'..n..'/'..tostring(attrs.TOOLS_Name)
              end
            end
          end
          if not row.fades then refused[#refused+1]='cannot read fades: '..name end
          row.before,row.after=0,0
          local needBefore=s==first and h or 0
          local needAfter=e==last and h or 0
          -- A side uses source only when the entire requested handle is spare.
          -- Still source-frame counters do not represent unused picture.
          if row.fusion==0 and row.mediaType~='Still' and row.frames and row.sourceStart and row.sourceEnd then
            if row.sourceStart>=needBefore then row.before=needBefore end
            if row.frames-1-row.sourceEnd>=needAfter then row.after=needAfter end
          end
          if row.fades then
            if (row.fades.FadeIn or 0)>0 then row.before=0 end
            if (row.fades.FadeOut or 0)>0 then row.after=0 end
          end
          row.heldBefore=needBefore-row.before
          row.heldAfter=needAfter-row.after
          row.handleSources={before=needBefore==0 and 'none (internal entrance)' or (row.before>0 and 'source' or 'held still'),
            after=needAfter==0 and 'none (internal exit)' or (row.after>0 and 'source' or 'held still')}
          rows[#rows+1]=row; originals[#originals+1]={item=c,media=m,row=row}
          lowest=math.min(lowest,track)
        end
      end
    end
  end
  for _,r in ipairs(rows) do
    if r.trackEnabled~=safe(tl.GetIsTrackEnabled,tl,'video',lowest) then
      refused[#refused+1]='mixed video-track enabled states: '..r.name
    end
  end
  for _,r in ipairs(rows) do
    if r.enabled~=rows[1].enabled then refused[#refused+1]='mixed on/off: pack by hand'; break end
  end
  if #rows==0 then refused[#refused+1]='no fully contained video clips' end
  local plan={timeline=tl:GetName(),start=first,['end']=last,handles=h,name=args.name,items=rows,warnings=warnings,refused=refused,
    lowestTrack=lowest~=math.huge and lowest or nil,timelineStart=tl:GetStartFrame(),timelineEnd=tl:GetEndFrame()}
  -- Bind the later apply to the exact preflight state, including every property/fade.
  local function fingerprint(v)
    if type(v)~='table' then return env.json(v) end
    local keys={}
    for k in pairs(v) do if k~='__flags' then keys[#keys+1]=k end end
    table.sort(keys,function(a,b) return tostring(a)<tostring(b) end)
    local out={}
    for _,k in ipairs(keys) do out[#out+1]=env.json(k)..':'..fingerprint(v[k]) end
    return '{'..table.concat(out,',')..'}'
  end
  plan.signature=fingerprint(plan)
  if args.action=='plan' or #refused>0 then plan.status=#refused>0 and 'refused' or 'planned'; return plan end
  assert(args.action=='apply' or args.action=='prepare_hold','unknown pack_section action')
  assert(args.signature==plan.signature,'timeline changed since pack_section preflight')

  local previous=p:GetCurrentTimeline()
  local temps, backups, exports, copies = {}, {}, {}, {}
  local deleted, final, compound = false,nil,nil
  local captureTrack, captureTrackEnabled
  local prepared=false
  local pool=p:GetMediaPool()
  local stage=tl:GetEndFrame()+1000+h
  local span=last-first
  local function remove(items)
    if #items>0 then assert(tl:DeleteClips(items,false),'temporary cleanup failed') end
  end
  local function same(a,b)
    if type(a)=='number' and type(b)=='number' then return math.abs(a-b)<0.0001 end
    return a==b
  end
  local function restoreAttributes(o,c)
    assert(o.item:CopyAttributes({c},{allVideoAttributes=true,allClipAttributes=true}), 'CopyAttributes failed: '..o.row.name)
    for k,v in pairs(o.row.properties) do
      if k~='__flags' and not same(c:GetProperty(k),v) then
        assert(c:SetProperty(k,v),'cannot copy property '..k..': '..o.row.name)
      end
    end
    assert(c:SetFades(o.row.fades),'cannot copy fades: '..o.row.name)
    assert(c:SetClipEnabled(o.row.enabled),'cannot copy enabled state: '..o.row.name)
    assert(c:GetFusionCompCount()==o.row.fusion,'Fusion comp count mismatch: '..o.row.name)
    local props=c:GetProperty()
    for k,v in pairs(o.row.properties) do if k~='__flags' then assert(same(props[k],v),'property mismatch '..k..': '..o.row.name) end end
    local fades=c:GetFades()
    for k,v in pairs(o.row.fades) do if k~='__flags' then assert(same(fades[k],v),'fade mismatch: '..o.row.name) end end
  end
  local function clone(o,at,before,after,collector)
    local r=o.row
    local duration=r['end']-r.start+before+after
    local sourceStart=math.max(0,r.sourceStart-before)
    local function append(record)
      local list=pool:AppendToTimeline({{mediaPoolItem=o.media,startFrame=sourceStart,
        endFrame=sourceStart+duration-1,trackIndex=r.track,recordFrame=record,mediaType=1}})
      assert(list and #list==1,'AppendToTimeline failed: '..r.name)
      local c=list[1]; temps[#temps+1]=c
      return c
    end
    local c=append(at)
    local defaults=c:GetProperty()
    -- Still source frames do not encode their duration. Match the original trim
    -- offsets, compensating recordFrame for SetLeftOffset's change to the start.
    local left=r.left-before
    local shift=left-c:GetLeftOffset()
    if shift~=0 then
      remove({c}); table.remove(temps)
      c=append(at-shift)
    end
    -- Import before native trims: Resolve then advances the composition range
    -- with the trim, preserving negative Fusion time origins without node edits.
    for _,path in ipairs(o.exports or {}) do assert(c:ImportFusionComp(path),'cannot import unchanged Fusion comp: '..o.row.name) end
    assert(c:SetLeftOffset(left,false,false),'cannot set left offset: '..r.name)
    assert(c:SetRightOffset(c:GetRightOffset()+c:GetDuration()-duration,false,false),'cannot size copy: '..r.name)
    assert(c:GetStart()==at and c:GetEnd()==at+duration,'copy geometry mismatch: '..r.name)
    if r.mediaType~='Still' and r.fusion==0 then
      assert(c:GetSourceStartFrame()==r.sourceStart-before and c:GetSourceEndFrame()==r.sourceEnd+after,
        'copy source mapping mismatch (retime or frame-rate conversion): '..r.name)
    end
    restoreAttributes(o,c)
    for n=1,r.fusion do
      local original=o.item:GetFusionCompByIndex(n):GetAttrs()
      local actual=c:GetFusionCompByIndex(n):GetAttrs()
      for _,key in ipairs({'COMPN_GlobalStart','COMPN_GlobalEnd'}) do
        assert(actual[key]==original[key],'Fusion composition time range mismatch: '..r.name..' '..key)
      end
    end
    collector[#collector+1]=c
    return c,defaults
  end
  local ok,result=xpcall(function()
    assert(p:SetCurrentTimeline(tl),'cannot select packing timeline')
    -- Export complete comps unchanged; no node reads or edits.
    for i,o in ipairs(originals) do
      o.exports={}
      for n=1,o.row.fusion do
        local path=string.format('%s/pack_%s_%d_%d.comp',env.output,tostring(args.token),i,n)
        assert(o.item:ExportFusionComp(path,n),'cannot preserve Fusion comp: '..o.row.name)
        exports[#exports+1]=path; o.exports[#o.exports+1]=path
      end
      if args.action~='prepare_hold' then
      -- An untouched backup outside the staging area also carries grades/effects
      -- for rollback after the originals have been deleted.
      clone(o,stage+span+2000+o.row.start-first,0,0,backups)
      end
    end
    if args.action=='prepare_hold' then
      local o=assert(originals[args.index],'invalid hold clip index')
      captureTrack=o.row.track; captureTrackEnabled=o.row.trackEnabled
      local c,defaults=clone(o,stage,0,0,{})
      -- Capture source/Fusion output before Edit-page Inspector transforms; the
      -- held PNG receives those original properties exactly once at placement.
      for k,v in pairs(defaults) do
        if k~='__flags' and not same(c:GetProperty(k),v) then assert(c:SetProperty(k,v),'cannot neutralize hold property '..k) end
      end
      assert(c:SetFades({FadeIn=0,FadeOut=0}),'cannot neutralize hold fades')
      assert(c:SetClipEnabled(true),'cannot enable hold capture')
      assert(tl:SetTrackEnable('video',captureTrack,true),'cannot enable hold track')
      prepared=true
      return {status='prepared',start=c:GetStart(),duration=c:GetDuration(),track=captureTrack,trackEnabled=captureTrackEnabled}
    end
    for _,o in ipairs(originals) do
      clone(o,stage+o.row.start-first-o.row.before,o.row.before,o.row.after,copies)
    end
    local folder=pool:GetCurrentFolder()
    local importedOK,importError=pcall(function()
      local bin
      local root=pool:GetRootFolder()
      for _,f in ipairs(root:GetSubFolderList() or {}) do if f:GetName()=='pack handles' then bin=f end end
      for i,o in ipairs(originals) do
        local r=o.row
        for _,side in ipairs({'Before','After'}) do
          local count=r['held'..side]
          if count>0 then
            local path=assert(args.holds and args.holds[tostring(i)] and args.holds[tostring(i)][side], 'missing held still: '..r.name..' '..side)
            bin=bin or assert(pool:AddSubFolder(root,'pack handles'),'cannot create pack handles bin')
            assert(pool:SetCurrentFolder(bin),'cannot select pack handles bin')
            local media=pool:ImportMedia({path})
            assert(media and #media==1,'cannot import held still: '..path)
            local at=side=='Before' and stage-count or stage+span
            local list=pool:AppendToTimeline({{mediaPoolItem=media[1],startFrame=0,endFrame=count-1,
              recordFrame=at,trackIndex=r.track,mediaType=1}})
            assert(list and #list==1,'cannot append held still')
            local c=list[1];temps[#temps+1]=c
            assert(c:SetRightOffset(c:GetRightOffset()+c:GetDuration()-count,false,false),'cannot size held still')
            for k,v in pairs(r.properties) do if k~='__flags' and not same(c:GetProperty(k),v) then assert(c:SetProperty(k,v),'cannot set held property '..k) end end
            assert(c:SetClipEnabled(r.enabled),'cannot set held enabled state')
            assert(c:GetStart()==at and c:GetEnd()==at+count,'held still geometry mismatch')
            for k,v in pairs(r.properties) do if k~='__flags' then assert(same(c:GetProperty(k),v),'held property mismatch '..k) end end
            copies[#copies+1]=c
          end
        end
      end
    end)
    assert(pool:SetCurrentFolder(folder),'cannot restore media pool folder')
    assert(importedOK,importError)
    plan.innerItems={}
    for _,c in ipairs(copies) do
      plan.innerItems[#plan.innerItems+1]={name=c:GetName(),start=c:GetStart()-(stage-h),['end']=c:GetEnd()-(stage-h),
        enabled=c:GetClipEnabled(),properties=c:GetProperty()}
    end
    compound=tl:CreateCompoundClip(copies,{name=args.name})
    assert(compound,'CreateCompoundClip failed')
    -- Compound construction consumed the copies; only backups + compound remain.
    temps={compound}
    for _,c in ipairs(backups) do temps[#temps+1]=c end
    local media=assert(compound:GetMediaPoolItem(),'compound has no media pool item')
    local compoundStart,compoundEnd=compound:GetStart(),compound:GetEnd()
    local offset=stage-compoundStart
    assert(offset>=0 and compoundEnd>=stage+span,'compound does not cover the requested visible range')
    assert(offset==h and compoundEnd-compoundStart==span+2*h,'compound inner length/handles mismatch')
    local source=compound:GetSourceStartFrame()+offset
    -- All original video is removed without ripple. Audio is never passed here.
    local list={}; for _,o in ipairs(originals) do list[#list+1]=o.item end
    assert(tl:DeleteClips(list,false),'cannot delete originals'); deleted=true
    local placed=pool:AppendToTimeline({{mediaPoolItem=media,startFrame=source,endFrame=source+span-1,
      trackIndex=lowest,recordFrame=first,mediaType=1}})
    assert(placed and #placed==1,'cannot place final compound'); final=placed[1]
    assert(final:GetStart()==first and final:GetEnd()<=last,'final compound placement exceeds the vacated range')
    assert(final:GetSourceStartFrame()==source,'final compound source in-point mismatch')
    -- Studio 21.1.2 reports the requested source end but appends compounds one
    -- timeline frame shorter. Correct only inside the now-vacant section.
    assert(final:SetRightOffset(final:GetRightOffset()+final:GetDuration()-span,false,false),
      'cannot trim final compound to visible range')
    assert(final:GetStart()==first and final:GetEnd()==last,'final compound range mismatch')
    assert(final:SetClipEnabled(rows[1].enabled),'cannot preserve compound enabled state')
    assert(final:GetClipEnabled()==rows[1].enabled,'compound enabled state mismatch')
    remove(temps); temps={}
    plan.status='packed'; plan.compound={name=final:GetName(),track=lowest,start=final:GetStart(),['end']=final:GetEnd(),
      handleBefore=offset,handleAfter=compoundEnd-(stage+span),sourceStart=source,innerLength=compoundEnd-compoundStart,mediaFrames=tonumber(media:GetClipProperty('Frames')),enabled=final:GetClipEnabled()}
    return plan
  end,debug.traceback)
  if not ok then
    local recovered,why=pcall(function()
      if final then remove({final}) end
      if deleted then
        for i,o in ipairs(originals) do
          -- Backups remain valid until final placement succeeds.
          o.item=assert(backups[i],'rollback backup missing')
          clone(o,o.row.start,0,0,{})
        end
      end
      -- Only remove scratch items, never the just-restored items.
      local scratch={}
      for t=1,tl:GetTrackCount('video') do for _,c in ipairs(tl:GetItemListInTrack('video',t) or {}) do
        if c:GetStart()>=stage-h then scratch[#scratch+1]=c end
      end end
      remove(scratch)
    end)
    if not recovered then result=result..'\nROLLBACK FAILED: '..tostring(why) end
  end
  local trackRestored=true
  if captureTrack and not prepared then trackRestored=tl:SetTrackEnable('video',captureTrack,captureTrackEnabled) end
  local restored=p:SetCurrentTimeline(previous)
  assert(trackRestored,'cannot restore capture track')
  if not restored then error('RESTORE CURRENT TIMELINE FAILED; '..tostring(result)) end
  if not ok then error(result) end
  return result
end
