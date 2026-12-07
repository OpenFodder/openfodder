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

#pragma once

struct sGameVersion;
class cCampaign;
class cMapData;

struct cResource_File {
	std::string		mName;
	uint32			mAddressStart;
	uint32			mSize;

	cResource_File( std::string pName, uint32 pStart, uint32 pEnd ) : 
		mName( pName ), mAddressStart( pStart ), mSize( pEnd ) { }

};

class cResources {
public:
	explicit cResources(const sGameVersion& pVersion);
	virtual ~cResources() = default;

	virtual tSharedBuffer fileGet(const std::string& pFilename) const;
	std::shared_ptr<cMapData> LoadCampaignPhase(const cCampaign& pCampaign, const std::string& pBasename) const;
	virtual SDL_Scancode MapMissionKey(SDL_Scancode pKey) const { return pKey; }
	virtual int MapMissionMouseButton(int pButton) const { return pButton; }
	virtual tSharedBuffer FindPackFile(const std::string& pFilename) const;
	size_t fileLoadTo(const std::string& pFilename, uint8* pTarget);

	static tSharedBuffer ReadFile(const std::string& pPath);

protected:
	const sGameVersion& Version() const { return mVersion; }
	tSharedBuffer ReadLooseFile(const std::string& pFilename) const;
	virtual std::shared_ptr<cMapData> LoadRetailPhase(const cCampaign& pCampaign, const std::string& pBasename) const;

private:
	std::shared_ptr<cMapData> LoadOriginalPhase(const cCampaign& pCampaign, const std::string& pBasename, bool pCF2) const;
	const sGameVersion& mVersion;
};
