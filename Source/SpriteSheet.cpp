/*
*  Open Fodder
*  ---------------
*
*  Copyright (C) 2008-2026 Open Fodder
*
*  This program is free software; you can redistribute it and/or modify
*  it under the terms of the GNU General Public License as published by
*  the Free Software Foundation; either version 3 of the License, or
*  (at your option) any later version.
*
*  This program is distributed in the hope that it will be useful,
*  but WITHOUT ANY WARRANTY; without even the implied warranty of
*  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
*  GNU General Public License for more details.
*
*  You should have received a copy of the GNU General Public License along
*  with this program; if not, write to the Free Software Foundation, Inc.,
*  51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.
*
*/

#include "stdafx.hpp"

SpriteSource sSpriteSheet::GetDrawSource(cGraphics& pGraphics) const {
	return pGraphics.GetSpriteFrameSource(*this);
}

SpriteSource cGraphics::GetSpriteFrameSource(const sSpriteSheet& pFrame) {
	auto source = GetSpriteSource(pFrame.mLoadSegment, pFrame.mPalleteIndex & 0xFF);
	if (source.mData)
		source.mData += pFrame.mLoadOffset;
	return source;
}

SpriteDraw sSpriteSheet::MakeDraw(cGraphics& pGraphics, int pX, int pY) const {
	return { GetDrawSource(pGraphics), pX, pY, mColCount, mRowCount };
}
