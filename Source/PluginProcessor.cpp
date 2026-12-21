#include "PluginProcessor.h"
#include "PluginEditor.h"

juce::AudioProcessorValueTreeState::ParameterLayout SimpleDelayAudioProcessor::createParameterLayout()
{
    juce::AudioProcessorValueTreeState::ParameterLayout layout;

    layout.add(std::make_unique<juce::AudioParameterFloat>(
        juce::ParameterID{ "delayTime", 1 },
        "Delay Time",
        juce::NormalisableRange<float>(1.0f, 2000.0f, 1.0f),
        500.0f,
        juce::AudioParameterFloatAttributes().withLabel("ms")));

    return layout;
}

SimpleDelayAudioProcessor::SimpleDelayAudioProcessor()
    : AudioProcessor(BusesProperties()
          .withInput("Input", juce::AudioChannelSet::stereo(), true)
          .withOutput("Output", juce::AudioChannelSet::stereo(), true)),
      apvts(*this, nullptr, "PARAMETERS", createParameterLayout())
{
}

void SimpleDelayAudioProcessor::prepareToPlay(double sampleRate, int samplesPerBlock)
{
    juce::ignoreUnused(samplesPerBlock);
    currentSampleRate = sampleRate;

    // Set maximum delay in samples for all delay lines (2 seconds at current sample rate)
    int maxDelayInSamples = static_cast<int>(2.0 * sampleRate);
    for (auto& delayLine : delayLines)
    {
        delayLine.setMaximumDelayInSamples(maxDelayInSamples);
    }
}

void SimpleDelayAudioProcessor::releaseResources()
{
}

bool SimpleDelayAudioProcessor::isBusesLayoutSupported(const BusesLayout& layouts) const
{
    const auto input = layouts.getMainInputChannelSet();
    const auto output = layouts.getMainOutputChannelSet();
    return input == output &&
           (output == juce::AudioChannelSet::mono() ||
            output == juce::AudioChannelSet::stereo());
}

void SimpleDelayAudioProcessor::processBlock(juce::AudioBuffer<float>& buffer,
                                              juce::MidiBuffer& midiMessages)
{
    juce::ScopedNoDenormals noDenormals;
    juce::ignoreUnused(midiMessages);

    auto totalNumInputChannels = getTotalNumInputChannels();
    auto totalNumOutputChannels = getTotalNumOutputChannels();

    // Clear any output channels that don't have corresponding input channels
    for (auto i = totalNumInputChannels; i < totalNumOutputChannels; ++i)
        buffer.clear(i, 0, buffer.getNumSamples());

    // Get the current delay time parameter in milliseconds
    auto delayTimeMs = apvts.getRawParameterValue("delayTime")->load();
    auto delayTimeSamples = (delayTimeMs / 1000.0f) * static_cast<float>(currentSampleRate);

    // Process each channel through the delay line
    for (int channel = 0; channel < totalNumInputChannels; ++channel)
    {
        auto* channelData = buffer.getWritePointer(channel);
        auto& delayLine = delayLines[channel];

        // Set the delay
        delayLine.setDelay(delayTimeSamples);

        // Process each sample
        for (int sample = 0; sample < buffer.getNumSamples(); ++sample)
        {
            auto input = channelData[sample];
            auto delayed = delayLine.popSample(channel);
            delayLine.pushSample(channel, input);
            channelData[sample] = delayed;
        }
    }
}

juce::AudioProcessorEditor* SimpleDelayAudioProcessor::createEditor()
{
    return new SimpleDelayAudioProcessorEditor(*this);
}

void SimpleDelayAudioProcessor::getStateInformation(juce::MemoryBlock& destData)
{
    auto state = apvts.copyState();
    std::unique_ptr<juce::XmlElement> xml(state.createXml());
    copyXmlToBinary(*xml, destData);
}

void SimpleDelayAudioProcessor::setStateInformation(const void* data, int sizeInBytes)
{
    std::unique_ptr<juce::XmlElement> xmlState(getXmlFromBinary(data, sizeInBytes));
    if (xmlState.get() != nullptr)
        if (xmlState->hasTagName(apvts.state.getType()))
            apvts.replaceState(juce::ValueTree::fromXml(*xmlState));
}

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter()
{
    return new SimpleDelayAudioProcessor();
}
